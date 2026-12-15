import secrets
import string

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Movie(models.Model):
    """Represents a movie currently showing in theaters."""

    title = models.CharField(max_length=200)
    description = models.TextField()
    genre = models.CharField(max_length=100)
    duration_mins = models.PositiveIntegerField()
    language = models.CharField(max_length=60)
    release_date = models.DateField()
    poster = models.ImageField(upload_to='posters/', blank=True, null=True)
    poster_url = models.CharField(max_length=500, blank=True)
    rating = models.DecimalField(
        max_digits=3,
        decimal_places=1,
        validators=[MinValueValidator(0), MaxValueValidator(10)],
    )

    class Meta:
        ordering = ['-release_date', 'title']

    def __str__(self):
        return self.title

    @property
    def display_poster_url(self):
        """Return uploaded poster file URL if present, otherwise fallback to poster_url."""
        if self.poster:
            return self.poster.url
        return self.poster_url

    @property
    def duration_formatted(self):
        hours, mins = divmod(self.duration_mins, 60)
        if hours and mins:
            return f'{hours}h {mins}m'
        if hours:
            return f'{hours}h'
        return f'{mins}m'


class Theater(models.Model):
    """Represents a cinema theater and its seating layout dimensions."""

    name = models.CharField(max_length=150)
    city = models.CharField(max_length=100)
    total_rows = models.PositiveIntegerField(default=6, validators=[MinValueValidator(1), MaxValueValidator(26)])
    seats_per_row = models.PositiveIntegerField(default=8, validators=[MinValueValidator(1), MaxValueValidator(30)])

    class Meta:
        ordering = ['city', 'name']

    def __str__(self):
        return f'{self.name} ({self.city})'

    def seat_rows(self):
        """Return uppercase row labels, e.g. ['A', 'B', ..., 'F']."""
        return [chr(65 + idx) for idx in range(self.total_rows)]

    def seat_numbers(self):
        """Return 1-indexed seat numbers per row."""
        return list(range(1, self.seats_per_row + 1))

    def valid_seat_codes(self):
        """Return the set of all valid seat codes for this theater."""
        return {f'{row}{num}' for row in self.seat_rows() for num in self.seat_numbers()}

    @property
    def total_capacity(self):
        return self.total_rows * self.seats_per_row


class Showtime(models.Model):
    """Represents a scheduled screening of a movie at a theater."""

    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, related_name='showtimes')
    theater = models.ForeignKey(Theater, on_delete=models.CASCADE, related_name='showtimes')
    show_date = models.DateField()
    show_time = models.TimeField()
    ticket_price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ['show_date', 'show_time']
        unique_together = ('movie', 'theater', 'show_date', 'show_time')

    def __str__(self):
        return f'{self.movie.title} @ {self.theater.name} ({self.show_date} {self.show_time.strftime("%H:%M")})'

    def get_booked_seats(self):
        """Return a sorted list of seat codes already confirmed for this showtime."""
        booked = set()
        confirmed_bookings = self.bookings.filter(status=Booking.Status.CONFIRMED).values_list('seats', flat=True)
        for seats_str in confirmed_bookings:
            for code in seats_str.split(','):
                cleaned = code.strip().upper()
                if cleaned:
                    booked.add(cleaned)
        return sorted(booked)

    @property
    def available_seat_count(self):
        return max(self.theater.total_capacity - len(self.get_booked_seats()), 0)


class Booking(models.Model):
    """Represents a user's ticket reservation for a specific showtime."""

    class Status(models.TextChoices):
        CONFIRMED = 'Confirmed', 'Confirmed'
        CANCELLED = 'Cancelled', 'Cancelled'

    class PaymentMethod(models.TextChoices):
        CARD = 'Card', 'Card'
        UPI = 'UPI', 'UPI'
        NET_BANKING = 'Net Banking', 'Net Banking'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='bookings')
    showtime = models.ForeignKey(Showtime, on_delete=models.CASCADE, related_name='bookings')
    seats = models.CharField(max_length=255, help_text='Comma-separated seat codes, e.g. A1,A2')
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    booking_time = models.DateTimeField(auto_now_add=True)
    booking_reference = models.CharField(max_length=20, unique=True, editable=False)
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CARD,
    )
    transaction_id = models.CharField(
        max_length=24,
        unique=True,
        editable=False,
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIRMED)

    class Meta:
        ordering = ['-booking_time']

    def __str__(self):
        return f'{self.booking_reference} ({self.user.username} - {self.status})'

    @staticmethod
    def generate_reference():
        """Generate a unique booking reference like CINE-8K3M9Q."""
        alphabet = string.ascii_uppercase + string.digits
        while True:
            code = 'CINE-' + ''.join(secrets.choice(alphabet) for _ in range(6))
            if not Booking.objects.filter(booking_reference=code).exists():
                return code

    @staticmethod
    def generate_transaction_id():
        """Generate a unique mock transaction ID like TXN-8K3M9Q2P."""
        alphabet = string.ascii_uppercase + string.digits
        while True:
            txn_id = 'TXN-' + ''.join(secrets.choice(alphabet) for _ in range(8))
            if not Booking.objects.filter(transaction_id=txn_id).exists():
                return txn_id

    def save(self, *args, **kwargs):
        if not self.booking_reference:
            self.booking_reference = self.generate_reference()
        if not self.transaction_id:
            self.transaction_id = self.generate_transaction_id()
        super().save(*args, **kwargs)

    @property
    def seat_list(self):
        return [s.strip().upper() for s in self.seats.split(',') if s.strip()]
