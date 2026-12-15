from datetime import date, timedelta

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, router, transaction
from django.forms.models import BaseInlineFormSet, BaseModelFormSet
from django.utils import timezone
from django.utils.html import format_html

from .models import Booking, Movie, Showtime, Theater

admin.site.site_header = 'BookYourShow Administration'
admin.site.site_title = 'BookYourShow Admin'
admin.site.index_title = 'Welcome to BookYourShow Portal'


def _format_duplicate_showtime_message(movie, theater, show_date, show_time):
    """Build a human-readable validation message naming the duplicated showtime slot."""
    return (
        f"Duplicate showtime: '{movie.title}' at '{theater}' on "
        f"{show_date.strftime('%Y-%m-%d')} at {show_time.strftime('%H:%M')} already exists."
    )


def _validate_showtime_formset_uniqueness(forms_list, all_formset_pks, parent_movie=None):
    """
    Validate unique (movie, theater, show_date, show_time) across a Showtime formset
    and against database records outside the formset.

    Django skips unique_together checks when non-editable fields (e.g. movie/theater in
    list_editable) are omitted from the ModelForm; this helper enforces them explicitly.
    """
    active_entries = []
    for form in forms_list:
        if not form.is_valid():
            continue
        cleaned = getattr(form, 'cleaned_data', None)
        if not cleaned or cleaned.get('DELETE', False):
            continue

        movie = cleaned.get('movie') or parent_movie or getattr(form.instance, 'movie', None)
        theater = cleaned.get('theater') or getattr(form.instance, 'theater', None)
        show_date = cleaned.get('show_date')
        show_time = cleaned.get('show_time')
        if not (movie and theater and show_date and show_time):
            continue

        key = (movie.pk, theater.pk, show_date, show_time)
        active_entries.append((form, movie, theater, show_date, show_time, key))

    if not active_entries:
        return

    # Check unchanged rows first so collisions blame the newly edited/added row(s).
    ordered_entries = sorted(active_entries, key=lambda entry: entry[0].has_changed())

    movie_ids = {entry[1].pk for entry in active_entries}
    existing_db_keys = set(
        Showtime.objects.filter(movie_id__in=movie_ids)
        .exclude(pk__in=all_formset_pks)
        .values_list('movie_id', 'theater_id', 'show_date', 'show_time')
    )

    seen_keys = set()
    errors = []
    for form, movie, theater, show_date, show_time, key in ordered_entries:
        if key in seen_keys or key in existing_db_keys:
            msg = _format_duplicate_showtime_message(movie, theater, show_date, show_time)
            form.add_error(None, msg)
            if msg not in errors:
                errors.append(msg)
        else:
            seen_keys.add(key)

    if errors:
        raise ValidationError(errors)


def _find_free_temp_date(movie_id, theater_id, show_time, reserved_keys):
    """Find a non-conflicting temporary show_date within an atomic swap transaction."""
    candidate = date(1900, 1, 1)
    while (
        (movie_id, theater_id, candidate, show_time) in reserved_keys
        or Showtime.objects.filter(
            movie_id=movie_id,
            theater_id=theater_id,
            show_date=candidate,
            show_time=show_time,
        ).exists()
    ):
        candidate += timedelta(days=1)
    return candidate


def _save_showtime_objects_safely(entries, save_fn):
    """
    Save updated/created Showtime objects without intermediate UNIQUE constraint crashes
    when users swap or shift multiple showtime slots in one bulk save.

    `entries` is a list of (form, obj, original_key_or_none).
    `save_fn(form, obj)` persists `obj` and performs admin logging/related saves.
    """
    if not entries:
        return

    existing_pks = [obj.pk for _, obj, _ in entries if obj.pk is not None]
    occupied_keys = set(
        Showtime.objects.filter(pk__in=existing_pks).values_list(
            'movie_id', 'theater_id', 'show_date', 'show_time'
        )
    )

    pending = list(entries)
    parked = []

    while pending:
        progressed = False
        remaining = []
        for form, obj, orig_key in pending:
            target_key = (obj.movie_id, obj.theater_id, obj.show_date, obj.show_time)
            # Safe to save now if target slot isn't held by another pending row (or is unchanged).
            if target_key == orig_key or target_key not in occupied_keys:
                save_fn(form, obj)
                if orig_key is not None:
                    occupied_keys.discard(orig_key)
                occupied_keys.add(target_key)
                progressed = True
            else:
                remaining.append((form, obj, orig_key))

        if not progressed:
            # Break a permutation cycle (e.g. swapping two showtimes) by parking one row.
            form, obj, orig_key = remaining.pop(0)
            target_date = obj.show_date
            temp_date = _find_free_temp_date(
                obj.movie_id, obj.theater_id, obj.show_time, occupied_keys
            )
            obj.show_date = temp_date
            obj.save(update_fields=['show_date'])
            if orig_key is not None:
                occupied_keys.discard(orig_key)
            temp_key = (obj.movie_id, obj.theater_id, temp_date, obj.show_time)
            occupied_keys.add(temp_key)
            parked.append((form, obj, target_date, temp_key))

        pending = remaining

    for form, obj, target_date, temp_key in parked:
        obj.show_date = target_date
        save_fn(form, obj)
        occupied_keys.discard(temp_key)
        occupied_keys.add((obj.movie_id, obj.theater_id, target_date, obj.show_time))


class ShowtimeAdminForm(forms.ModelForm):
    class Meta:
        model = Showtime
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        movie = cleaned.get('movie')
        theater = cleaned.get('theater')
        show_date = cleaned.get('show_date')
        show_time = cleaned.get('show_time')
        if movie and theater and show_date and show_time:
            conflict = Showtime.objects.filter(
                movie=movie,
                theater=theater,
                show_date=show_date,
                show_time=show_time,
            )
            if self.instance.pk:
                conflict = conflict.exclude(pk=self.instance.pk)
            if conflict.exists():
                raise ValidationError(
                    _format_duplicate_showtime_message(movie, theater, show_date, show_time)
                )
        return cleaned

    def validate_unique(self):
        # Uniqueness is checked in clean() with a detailed Movie/Theater/Date/Time message.
        pass


class ShowtimeChangelistFormSet(BaseModelFormSet):
    """Validate unique_together across list_editable rows and against the database."""

    def clean(self):
        super().clean()
        all_pks = {form.instance.pk for form in self.forms if form.instance.pk}
        _validate_showtime_formset_uniqueness(self.forms, all_pks)


class ShowtimeInlineFormSet(BaseInlineFormSet):
    """Validate unique_together across MovieAdmin inline rows and against the database."""

    def clean(self):
        super().clean()
        all_pks = {form.instance.pk for form in self.forms if form.instance.pk}
        _validate_showtime_formset_uniqueness(self.forms, all_pks, parent_movie=self.instance)


class ShowtimeInline(admin.TabularInline):
    """Allow managing a movie's showtimes directly from the Movie admin page."""

    model = Showtime
    form = ShowtimeAdminForm
    formset = ShowtimeInlineFormSet
    extra = 1
    fields = ('theater', 'show_date', 'show_time', 'ticket_price')
    ordering = ('show_date', 'show_time')
    show_change_link = True


class ShowtimeUpcomingFilter(admin.SimpleListFilter):
    title = 'schedule status'
    parameter_name = 'upcoming'

    def lookups(self, request, model_admin):
        return (
            ('yes', 'Upcoming (Today or later)'),
            ('no', 'Past'),
        )

    def queryset(self, request, queryset):
        today = timezone.localdate()
        if self.value() == 'yes':
            return queryset.filter(show_date__gte=today)
        if self.value() == 'no':
            return queryset.filter(show_date__lt=today)
        return queryset


@admin.register(Movie)
class MovieAdmin(admin.ModelAdmin):
    list_display = ('title', 'genre', 'language', 'duration_mins', 'rating', 'release_date', 'has_poster')
    list_filter = ('genre', 'language', 'release_date')
    search_fields = ('title', 'description', 'genre')
    readonly_fields = ('poster_preview',)
    inlines = (ShowtimeInline,)

    def save_formset(self, request, form, formset, change):
        if formset.model is not Showtime:
            super().save_formset(request, form, formset, change)
            return

        formset.deleted_objects = []
        formset.changed_objects = []
        formset.new_objects = []

        for del_form in formset.deleted_forms:
            if del_form.instance.pk:
                formset.deleted_objects.append(del_form.instance)
                del_form.instance.delete()

        changed_forms = [
            f
            for f in formset.forms
            if f not in formset.deleted_forms and (f.has_changed() or f.instance.pk is None)
        ]
        existing_pks = [f.instance.pk for f in changed_forms if f.instance.pk is not None]
        orig_rows = {
            row['pk']: (row['movie_id'], row['theater_id'], row['show_date'], row['show_time'])
            for row in Showtime.objects.filter(pk__in=existing_pks).values(
                'pk', 'movie_id', 'theater_id', 'show_date', 'show_time'
            )
        }

        entries = []
        for f in changed_forms:
            orig_key = orig_rows.get(f.instance.pk)
            if orig_key is None and not f.has_changed():
                continue
            obj = f.save(commit=False)
            if not obj.movie_id:
                obj.movie = form.instance
            entries.append((f, obj, orig_key))

        def persist_inline_item(inline_form, obj):
            is_new = obj.pk is None
            obj.save()
            if is_new:
                formset.new_objects.append(obj)
            else:
                formset.changed_objects.append((obj, inline_form.changed_data))

        try:
            with transaction.atomic(using=router.db_for_write(Showtime)):
                _save_showtime_objects_safely(entries, persist_inline_item)
        except IntegrityError:
            self.message_user(
                request,
                'Could not save showtimes because a duplicate Movie, Theater, Date, and Time combination already exists.',
                messages.ERROR,
            )
    fieldsets = (
        (
            'Movie Details',
            {
                'fields': ('title', 'description', 'genre', 'language', 'duration_mins', 'rating', 'release_date'),
            },
        ),
        (
            'Poster Artwork',
            {
                'fields': ('poster', 'poster_url', 'poster_preview'),
                'description': 'Upload a JPG/PNG poster file directly or provide an external/media poster URL.',
            },
        ),
    )
    ordering = ('-release_date', 'title')

    @admin.display(boolean=True, description='Poster')
    def has_poster(self, obj):
        return bool(obj.display_poster_url)

    @admin.display(description='Poster Preview')
    def poster_preview(self, obj):
        if obj.display_poster_url:
            return format_html(
                '<img src="{}" alt="{}" style="max-height: 220px; border-radius: 8px; object-fit: cover;" />',
                obj.display_poster_url,
                obj.title,
            )
        return 'No poster uploaded yet.'


@admin.register(Theater)
class TheaterAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'total_rows', 'seats_per_row', 'total_capacity')
    list_filter = ('city',)
    search_fields = ('name', 'city')


@admin.register(Showtime)
class ShowtimeAdmin(admin.ModelAdmin):
    form = ShowtimeAdminForm
    list_display = ('movie', 'theater', 'show_date', 'show_time', 'ticket_price', 'is_upcoming')
    list_editable = ('show_date', 'show_time', 'ticket_price')
    list_filter = (ShowtimeUpcomingFilter, 'show_date', 'theater', 'movie')
    list_select_related = ('movie', 'theater')
    search_fields = ('movie__title', 'theater__name', 'theater__city')
    date_hierarchy = 'show_date'
    list_per_page = 30
    ordering = ('show_date', 'show_time')

    def get_changelist_formset(self, request, **kwargs):
        kwargs.setdefault('formset', ShowtimeChangelistFormSet)
        return super().get_changelist_formset(request, **kwargs)

    def _save_formset(self, request, formset):
        db_alias = router.db_for_write(self.model)
        changed_forms = [
            form
            for form in formset.forms
            if self.has_change_permission(request, form.instance) and form.has_changed()
        ]
        if not changed_forms:
            return

        orig_rows = {
            row['pk']: (row['movie_id'], row['theater_id'], row['show_date'], row['show_time'])
            for row in Showtime.objects.filter(
                pk__in=[f.instance.pk for f in changed_forms if f.instance.pk]
            ).values('pk', 'movie_id', 'theater_id', 'show_date', 'show_time')
        }

        entries = []
        for form in changed_forms:
            orig_key = orig_rows.get(form.instance.pk)
            obj = self.save_form(request, form, change=True)
            entries.append((form, obj, orig_key))

        def persist_item(form, obj):
            self.save_model(request, obj, form, change=True)
            self.save_related(request, form, formsets=[], change=True)
            change_msg = self.construct_change_message(request, form, None)
            self.log_change(request, obj, change_msg)

        try:
            with transaction.atomic(using=db_alias):
                _save_showtime_objects_safely(entries, persist_item)
        except IntegrityError:
            self.message_user(
                request,
                'Could not save showtimes because a duplicate Movie, Theater, Date, and Time combination already exists.',
                messages.ERROR,
            )
            return

        count = len(entries)
        plural = '' if count == 1 else 's'
        self.message_user(
            request,
            f'{count} showtime{plural} {"was" if count == 1 else "were"} changed successfully.',
            messages.SUCCESS,
        )

    @admin.display(boolean=True, description='Upcoming')
    def is_upcoming(self, obj):
        return obj.show_date >= timezone.localdate()


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        'booking_reference',
        'transaction_id',
        'user',
        'showtime',
        'seats',
        'payment_method',
        'total_amount',
        'status',
        'booking_time',
    )
    list_filter = ('status', 'payment_method', 'booking_time', 'showtime__show_date')
    search_fields = ('booking_reference', 'transaction_id', 'user__username', 'showtime__movie__title', 'seats')
    readonly_fields = ('booking_reference', 'transaction_id', 'booking_time')
    ordering = ('-booking_time',)
