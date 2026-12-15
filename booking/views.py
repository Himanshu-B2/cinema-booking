from collections import defaultdict
from decimal import Decimal
import re

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .forms import RegisterForm
from .models import Booking, Movie, Showtime

CONVENIENCE_FEE = Decimal('30.00')
NET_BANKING_OPTIONS = [
    'HDFC Bank',
    'ICICI Bank',
    'State Bank of India',
    'Axis Bank',
    'Kotak Mahindra Bank',
]


def home(request):
    """Display currently showing movies with search and genre filtering."""
    query = request.GET.get('q', '').strip()
    selected_genre = request.GET.get('genre', '').strip()

    movies = Movie.objects.all()
    if query:
        movies = movies.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(language__icontains=query)
        )
    if selected_genre:
        movies = movies.filter(genre__iexact=selected_genre)

    genres = (
        Movie.objects.order_by('genre')
        .values_list('genre', flat=True)
        .distinct()
    )

    return render(
        request,
        'booking/home.html',
        {
            'movies': movies,
            'genres': genres,
            'query': query,
            'selected_genre': selected_genre,
        },
    )


def movie_detail(request, movie_id):
    """Display movie details and upcoming showtimes grouped by date and theater."""
    movie = get_object_or_404(Movie, pk=movie_id)
    today = timezone.localdate()

    upcoming_showtimes = (
        movie.showtimes.filter(show_date__gte=today)
        .select_related('theater')
        .order_by('show_date', 'theater__name', 'show_time')
    )

    grouped_by_date = defaultdict(lambda: defaultdict(list))
    for showtime in upcoming_showtimes:
        grouped_by_date[showtime.show_date][showtime.theater].append(showtime)

    # Convert nested defaultdicts to ordered list of dicts for clean template rendering
    schedule = [
        {
            'date': show_date,
            'theaters': [
                {'theater': theater, 'showtimes': times}
                for theater, times in theaters_map.items()
            ],
        }
        for show_date, theaters_map in grouped_by_date.items()
    ]

    return render(
        request,
        'booking/movie_detail.html',
        {
            'movie': movie,
            'schedule': schedule,
        },
    )


def seat_selection(request, showtime_id):
    """Render the interactive cinema seat layout for a showtime."""
    showtime = get_object_or_404(
        Showtime.objects.select_related('movie', 'theater'),
        pk=showtime_id,
    )
    theater = showtime.theater
    booked_seats = showtime.get_booked_seats()

    return render(
        request,
        'booking/seat_selection.html',
        {
            'showtime': showtime,
            'theater': theater,
            'rows': theater.seat_rows(),
            'seat_numbers': theater.seat_numbers(),
            'booked_seats': booked_seats,
        },
    )


@require_GET
def showtime_booked_seats_api(request, showtime_id):
    """Return currently booked seats for a showtime as JSON."""
    showtime = get_object_or_404(Showtime.objects.select_related('theater'), pk=showtime_id)
    booked_seats = showtime.get_booked_seats()
    return JsonResponse(
        {
            'showtime_id': showtime.id,
            'booked_seats': booked_seats,
            'ticket_price': str(showtime.ticket_price),
            'total_capacity': showtime.theater.total_capacity,
        }
    )


def _parse_and_validate_seats(showtime, raw_seats):
    """Parse comma-separated seat codes and validate against the theater layout."""
    requested_list = sorted(
        {s.strip().upper() for s in raw_seats.split(',') if s.strip()}
    )
    if not requested_list:
        return None, 'Please select at least one seat before proceeding to checkout.'

    valid_seats = showtime.theater.valid_seat_codes()
    invalid_seats = [seat for seat in requested_list if seat not in valid_seats]
    if invalid_seats:
        return None, f'Invalid seat selection: {", ".join(invalid_seats)}.'

    return requested_list, None


def _validate_payment_payload(post_data):
    """Validate mock payment inputs for UPI, Card, or Net Banking."""
    payment_method = post_data.get('payment_method', '').strip()
    valid_methods = {
        Booking.PaymentMethod.UPI,
        Booking.PaymentMethod.CARD,
        Booking.PaymentMethod.NET_BANKING,
    }
    if payment_method not in valid_methods:
        return None, 'Please select a valid payment method.'

    if payment_method == Booking.PaymentMethod.UPI:
        upi_id = post_data.get('upi_id', '').strip()
        if not re.match(r'^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}$', upi_id):
            return None, 'Please enter a valid UPI ID (e.g. name@upi).'
    elif payment_method == Booking.PaymentMethod.CARD:
        card_name = post_data.get('card_name', '').strip()
        card_number = re.sub(r'\s+', '', post_data.get('card_number', ''))
        card_expiry = post_data.get('card_expiry', '').strip()
        card_cvv = post_data.get('card_cvv', '').strip()
        if not card_name:
            return None, 'Please enter the cardholder name.'
        if not (card_number.isdigit() and len(card_number) == 16):
            return None, 'Please enter a valid 16-digit card number.'
        if not re.match(r'^(0[1-9]|1[0-2])/\d{2}$', card_expiry):
            return None, 'Please enter a valid expiry date in MM/YY format.'
        if not (card_cvv.isdigit() and len(card_cvv) in (3, 4)):
            return None, 'Please enter a valid 3 or 4-digit CVV.'
    elif payment_method == Booking.PaymentMethod.NET_BANKING:
        bank_name = post_data.get('bank_name', '').strip()
        if not bank_name:
            return None, 'Please select a bank to proceed with Net Banking.'

    return payment_method, None


@login_required
def checkout(request, showtime_id):
    """Display order summary and process mock payment checkout atomically."""
    showtime = get_object_or_404(
        Showtime.objects.select_related('movie', 'theater'),
        pk=showtime_id,
    )

    raw_seats = (
        request.POST.get('seats') or request.GET.get('seats', '')
        if request.method == 'POST'
        else request.GET.get('seats', '')
    )
    requested_list, seat_error = _parse_and_validate_seats(showtime, raw_seats)
    if seat_error:
        messages.error(request, seat_error)
        return redirect('booking:seat_selection', showtime_id=showtime.id)

    already_booked = set(showtime.get_booked_seats())
    conflicts = [seat for seat in requested_list if seat in already_booked]
    if conflicts:
        messages.error(
            request,
            f'Sorry, seat(s) {", ".join(conflicts)} were just booked by someone else. '
            'Please choose different seats.',
        )
        return redirect('booking:seat_selection', showtime_id=showtime.id)

    seat_count = len(requested_list)
    ticket_subtotal = showtime.ticket_price * seat_count
    convenience_fee = CONVENIENCE_FEE
    total_amount = ticket_subtotal + convenience_fee

    payment_error = None
    selected_payment_method = Booking.PaymentMethod.UPI

    if request.method == 'POST':
        selected_payment_method = request.POST.get('payment_method', Booking.PaymentMethod.UPI).strip() or Booking.PaymentMethod.UPI
        payment_method, payment_error = _validate_payment_payload(request.POST)

        if not payment_error:
            with transaction.atomic():
                locked_showtime = Showtime.objects.select_for_update().get(pk=showtime.pk)
                locked_booked = set(locked_showtime.get_booked_seats())
                locked_conflicts = [seat for seat in requested_list if seat in locked_booked]

                if locked_conflicts:
                    messages.error(
                        request,
                        f'Sorry, seat(s) {", ".join(locked_conflicts)} were just booked by someone else. '
                        'Please choose different seats.',
                    )
                    return redirect('booking:seat_selection', showtime_id=showtime.id)

                ticket_subtotal = locked_showtime.ticket_price * seat_count
                total_amount = ticket_subtotal + CONVENIENCE_FEE
                booking = Booking.objects.create(
                    user=request.user,
                    showtime=locked_showtime,
                    seats=','.join(requested_list),
                    total_amount=total_amount,
                    payment_method=payment_method,
                    status=Booking.Status.CONFIRMED,
                )

            messages.success(request, f'Payment successful! Booking {booking.booking_reference} confirmed.')
            return redirect('booking:booking_confirmation', reference=booking.booking_reference)

    return render(
        request,
        'booking/checkout.html',
        {
            'showtime': showtime,
            'selected_seats': requested_list,
            'seats_csv': ','.join(requested_list),
            'seat_count': seat_count,
            'ticket_subtotal': ticket_subtotal,
            'convenience_fee': convenience_fee,
            'total_amount': total_amount,
            'selected_payment_method': selected_payment_method,
            'payment_error': payment_error,
            'form_values': request.POST if request.method == 'POST' else {},
            'banks': NET_BANKING_OPTIONS,
        },
    )


@login_required
def booking_confirmation(request, reference):
    """Display the confirmed ticket receipt."""
    booking = get_object_or_404(
        Booking.objects.select_related('showtime__movie', 'showtime__theater'),
        booking_reference=reference,
        user=request.user,
    )
    ticket_subtotal = booking.showtime.ticket_price * len(booking.seat_list)
    convenience_fee = max(booking.total_amount - ticket_subtotal, Decimal('0.00'))
    return render(
        request,
        'booking/booking_confirmation.html',
        {
            'booking': booking,
            'ticket_subtotal': ticket_subtotal,
            'convenience_fee': convenience_fee,
        },
    )


@login_required
def my_bookings(request):
    """Display the logged-in user's bookings with cancel support."""
    bookings = (
        Booking.objects.filter(user=request.user)
        .select_related('showtime__movie', 'showtime__theater')
        .order_by('-booking_time')
    )
    today = timezone.localdate()
    return render(
        request,
        'booking/my_bookings.html',
        {
            'bookings': bookings,
            'today': today,
        },
    )


@login_required
@require_POST
def cancel_booking(request, reference):
    """Cancel a confirmed booking owned by the logged-in user."""
    booking = get_object_or_404(
        Booking,
        booking_reference=reference,
        user=request.user,
    )
    if booking.status == Booking.Status.CANCELLED:
        messages.info(request, f'Booking {booking.booking_reference} is already cancelled.')
    else:
        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=['status'])
        messages.success(
            request,
            f'Booking {booking.booking_reference} has been cancelled and seats are now released.',
        )
    return redirect('booking:my_bookings')


def register_view(request):
    """Register a new user account and log them in."""
    if request.user.is_authenticated:
        return redirect('booking:home')

    next_url = request.GET.get('next') or request.POST.get('next') or ''

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f'Welcome to BookYourShow, {user.username}!')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('booking:home')
    else:
        form = RegisterForm()

    return render(
        request,
        'registration/register.html',
        {
            'form': form,
            'next': next_url,
        },
    )
