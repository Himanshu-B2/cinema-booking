from datetime import time, timedelta
from decimal import Decimal
import tempfile

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Booking, Movie, Showtime, Theater


class CinemaBookingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='alice', password='Password123!')
        self.other_user = User.objects.create_user(username='bob', password='Password123!')
        self.movie = Movie.objects.create(
            title='Dune: Part Two',
            description='Deep space saga on Arrakis.',
            genre='Sci-Fi',
            duration_mins=166,
            language='English',
            release_date=timezone.localdate() - timedelta(days=5),
            poster_url='/media/posters/dune-part-two.jpg',
            rating=Decimal('8.6'),
        )
        self.other_movie = Movie.objects.create(
            title='Spirited Away',
            description='A girl enters a mystical spirit world.',
            genre='Animation',
            duration_mins=125,
            language='Japanese',
            release_date=timezone.localdate() - timedelta(days=10),
            poster_url='/media/posters/spirited-away.jpg',
            rating=Decimal('8.9'),
        )
        self.theater = Theater.objects.create(
            name='Grand Lumiere IMAX',
            city='Mumbai',
            total_rows=6,
            seats_per_row=8,
        )
        self.showtime = Showtime.objects.create(
            movie=self.movie,
            theater=self.theater,
            show_date=timezone.localdate() + timedelta(days=1),
            show_time=time(19, 30),
            ticket_price=Decimal('300.00'),
        )

    def test_home_search_and_genre_filter(self):
        response = self.client.get(reverse('booking:home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'BookYourShow')
        self.assertNotContains(response, 'CineVault')
        self.assertContains(response, 'Dune: Part Two')
        self.assertContains(response, 'Spirited Away')

        filtered = self.client.get(reverse('booking:home'), {'q': 'Arrakis', 'genre': 'Sci-Fi'})
        self.assertEqual(filtered.status_code, 200)
        self.assertContains(filtered, 'Dune: Part Two')
        self.assertNotContains(filtered, 'Spirited Away')

    def test_movie_display_poster_prefers_uploaded_image(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                fake_jpg = SimpleUploadedFile('custom.jpg', b'\xff\xd8\xff\xe0test', content_type='image/jpeg')
                movie = Movie.objects.create(
                    title='Uploaded Poster Movie',
                    description='Has an uploaded poster.',
                    genre='Drama',
                    duration_mins=110,
                    language='English',
                    release_date=timezone.localdate(),
                    poster=fake_jpg,
                    poster_url='https://example.com/fallback.jpg',
                    rating=Decimal('8.0'),
                )
                self.assertEqual(movie.display_poster_url, movie.poster.url)
                self.assertIn('posters/custom', movie.display_poster_url)

    def test_movie_detail_and_seat_selection_api(self):
        detail_resp = self.client.get(reverse('booking:movie_detail', args=[self.movie.id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'Grand Lumiere IMAX')

        seats_resp = self.client.get(reverse('booking:seat_selection', args=[self.showtime.id]))
        self.assertEqual(seats_resp.status_code, 200)
        self.assertContains(seats_resp, 'data-seat="A1"')
        self.assertContains(seats_resp, 'data-seat="F8"')
        self.assertContains(seats_resp, reverse('booking:checkout', args=[self.showtime.id]))

        api_resp = self.client.get(reverse('booking:booked_seats_api', args=[self.showtime.id]))
        self.assertEqual(api_resp.status_code, 200)
        self.assertEqual(api_resp.json()['booked_seats'], [])

    def test_checkout_requires_login(self):
        url = reverse('booking:checkout', args=[self.showtime.id])
        get_resp = self.client.get(url, {'seats': 'A1,A2'})
        self.assertEqual(get_resp.status_code, 302)
        self.assertIn(reverse('booking:login'), get_resp.url)

        post_resp = self.client.post(url, {'seats': 'A1,A2', 'payment_method': 'UPI', 'upi_id': 'alice@upi'})
        self.assertEqual(post_resp.status_code, 302)
        self.assertIn(reverse('booking:login'), post_resp.url)
        self.assertEqual(Booking.objects.count(), 0)

    def test_checkout_get_displays_price_breakdown_and_rejects_empty_seats(self):
        self.client.force_login(self.user)
        checkout_url = reverse('booking:checkout', args=[self.showtime.id])

        empty_resp = self.client.get(checkout_url)
        self.assertRedirects(empty_resp, reverse('booking:seat_selection', args=[self.showtime.id]))

        resp = self.client.get(checkout_url, {'seats': 'A2,A1'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['selected_seats'], ['A1', 'A2'])
        self.assertEqual(resp.context['ticket_subtotal'], Decimal('600.00'))
        self.assertEqual(resp.context['convenience_fee'], Decimal('30.00'))
        self.assertEqual(resp.context['total_amount'], Decimal('630.00'))
        self.assertContains(resp, '630.00')

    def test_checkout_payment_validation_and_methods(self):
        self.client.force_login(self.user)
        checkout_url = reverse('booking:checkout', args=[self.showtime.id])

        # Invalid UPI ID re-renders checkout with error and creates no booking
        bad_upi = self.client.post(
            checkout_url,
            {'seats': 'A1', 'payment_method': 'UPI', 'upi_id': 'not-a-upi'},
        )
        self.assertEqual(bad_upi.status_code, 200)
        self.assertIsNotNone(bad_upi.context['payment_error'])
        self.assertEqual(Booking.objects.count(), 0)

        # Valid Card payment creates confirmed booking with transaction_id
        card_resp = self.client.post(
            checkout_url,
            {
                'seats': 'A1',
                'payment_method': 'Card',
                'card_name': 'Alice Doe',
                'card_number': '4111 1111 1111 1111',
                'card_expiry': '12/29',
                'card_cvv': '123',
            },
        )
        booking = Booking.objects.get()
        self.assertEqual(booking.payment_method, Booking.PaymentMethod.CARD)
        self.assertTrue(booking.transaction_id.startswith('TXN-'))
        self.assertEqual(booking.total_amount, Decimal('330.00'))
        self.assertRedirects(
            card_resp,
            reverse('booking:booking_confirmation', args=[booking.booking_reference]),
        )

        # Valid Net Banking payment for seat A2
        nb_resp = self.client.post(
            checkout_url,
            {
                'seats': 'A2',
                'payment_method': 'Net Banking',
                'bank_name': 'HDFC Bank',
            },
        )
        self.assertEqual(nb_resp.status_code, 302)
        nb_booking = Booking.objects.exclude(pk=booking.pk).get()
        self.assertEqual(nb_booking.payment_method, Booking.PaymentMethod.NET_BANKING)
        self.assertTrue(nb_booking.transaction_id.startswith('TXN-'))
        self.assertNotEqual(nb_booking.transaction_id, booking.transaction_id)

    def test_checkout_double_booking_prevention_and_cancel(self):
        self.client.force_login(self.user)
        checkout_url = reverse('booking:checkout', args=[self.showtime.id])

        # Confirm first booking via UPI checkout
        response = self.client.post(
            checkout_url,
            {
                'seats': 'B2,B1',
                'payment_method': 'UPI',
                'upi_id': 'alice@okicici',
            },
        )
        self.assertEqual(Booking.objects.count(), 1)
        booking = Booking.objects.first()
        self.assertEqual(booking.seats, 'B1,B2')
        self.assertEqual(booking.total_amount, Decimal('630.00'))
        self.assertEqual(booking.payment_method, Booking.PaymentMethod.UPI)
        self.assertTrue(booking.transaction_id.startswith('TXN-'))
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)
        self.assertRedirects(
            response,
            reverse('booking:booking_confirmation', args=[booking.booking_reference]),
        )

        # Confirmation & My Bookings show payment_method and transaction_id
        conf_resp = self.client.get(
            reverse('booking:booking_confirmation', args=[booking.booking_reference])
        )
        self.assertContains(conf_resp, 'BookYourShow')
        self.assertContains(conf_resp, 'UPI')
        self.assertContains(conf_resp, booking.transaction_id)

        my_resp = self.client.get(reverse('booking:my_bookings'))
        self.assertContains(my_resp, 'UPI')
        self.assertContains(my_resp, booking.transaction_id)

        # Verify booked seats appear in API
        api_resp = self.client.get(reverse('booking:booked_seats_api', args=[self.showtime.id]))
        self.assertEqual(api_resp.json()['booked_seats'], ['B1', 'B2'])

        # Attempt double-booking an overlapping seat as another user
        self.client.force_login(self.other_user)
        conflict_get = self.client.get(checkout_url, {'seats': 'B2,B3'})
        self.assertRedirects(
            conflict_get,
            reverse('booking:seat_selection', args=[self.showtime.id]),
        )
        conflict_post = self.client.post(
            checkout_url,
            {'seats': 'B2,B3', 'payment_method': 'UPI', 'upi_id': 'bob@upi'},
        )
        self.assertRedirects(
            conflict_post,
            reverse('booking:seat_selection', args=[self.showtime.id]),
        )
        self.assertEqual(Booking.objects.count(), 1)

        # Other user cannot view Alice's booking
        other_view = self.client.get(
            reverse('booking:booking_confirmation', args=[booking.booking_reference])
        )
        self.assertEqual(other_view.status_code, 404)

        # Alice cancels her booking -> seats become available again
        self.client.force_login(self.user)
        cancel_resp = self.client.post(
            reverse('booking:cancel_booking', args=[booking.booking_reference])
        )
        self.assertRedirects(cancel_resp, reverse('booking:my_bookings'))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)

        # Now Bob can book B2,B3 through checkout
        self.client.force_login(self.other_user)
        rebook_resp = self.client.post(
            checkout_url,
            {'seats': 'B2,B3', 'payment_method': 'UPI', 'upi_id': 'bob@upi'},
        )
        self.assertEqual(rebook_resp.status_code, 302)
        self.assertEqual(Booking.objects.filter(status=Booking.Status.CONFIRMED).count(), 1)

    def test_auth_register_login_logout_and_my_bookings(self):
        reg_get = self.client.get(reverse('booking:register'))
        self.assertContains(reg_get, 'BookYourShow')
        self.assertNotContains(reg_get, 'CineVault')

        reg_resp = self.client.post(
            reverse('booking:register'),
            {
                'username': 'charlie',
                'email': 'Charlie@Example.com',
                'password1': 'StrongPass99!',
                'password2': 'StrongPass99!',
            },
            follow=True,
        )
        self.assertRedirects(reg_resp, reverse('booking:home'))
        self.assertContains(reg_resp, 'Welcome to BookYourShow, charlie!')
        charlie = User.objects.get(username='charlie')
        self.assertEqual(charlie.email, 'charlie@example.com')
        self.assertNotEqual(charlie.password, 'StrongPass99!')
        self.assertTrue(charlie.check_password('StrongPass99!'))

        my_bookings_resp = self.client.get(reverse('booking:my_bookings'))
        self.assertEqual(my_bookings_resp.status_code, 200)

        # Log out and log in with username (including different case and whitespace)
        logout_resp = self.client.post(reverse('booking:logout'))
        self.assertRedirects(logout_resp, reverse('booking:home'))

        login_get = self.client.get(reverse('booking:login'))
        self.assertContains(login_get, 'BookYourShow')
        self.assertNotContains(login_get, 'CineVault')

        login_resp = self.client.post(
            reverse('booking:login'),
            {'username': '  ChArLiE  ', 'password': 'StrongPass99!'},
        )
        self.assertRedirects(login_resp, reverse('booking:home'))

        # Log out and log in with email (case-insensitive, trimmed)
        self.client.post(reverse('booking:logout'))
        email_login_resp = self.client.post(
            reverse('booking:login'),
            {'username': '  CHARLIE@example.com ', 'password': 'StrongPass99!'},
        )
        self.assertRedirects(email_login_resp, reverse('booking:home'))

        # Wrong password fails with form error
        self.client.post(reverse('booking:logout'))
        bad_login = self.client.post(
            reverse('booking:login'),
            {'username': 'charlie@example.com', 'password': 'WrongPassword!'},
        )
        self.assertEqual(bad_login.status_code, 200)
        self.assertTrue(bad_login.context['form'].errors)

    def test_register_rejects_duplicate_email_or_case_insensitive_username(self):
        dup_username = self.client.post(
            reverse('booking:register'),
            {
                'username': 'Alice',
                'email': 'alice2@example.com',
                'password1': 'StrongPass99!',
                'password2': 'StrongPass99!',
            },
        )
        self.assertEqual(dup_username.status_code, 200)
        self.assertIn('username', dup_username.context['form'].errors)

        User.objects.filter(pk=self.user.pk).update(email='alice@example.com')
        dup_email = self.client.post(
            reverse('booking:register'),
            {
                'username': 'alice2',
                'email': 'ALICE@example.com',
                'password1': 'StrongPass99!',
                'password2': 'StrongPass99!',
            },
        )
        self.assertEqual(dup_email.status_code, 200)
        self.assertIn('email', dup_email.context['form'].errors)

    def test_admin_login_with_username_and_email(self):
        User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='admin123',
        )

        # Login via site login with username
        site_resp = self.client.post(
            reverse('booking:login'),
            {'username': 'admin', 'password': 'admin123'},
        )
        self.assertRedirects(site_resp, reverse('booking:home'))
        self.client.post(reverse('booking:logout'))

        # Login via site login with email
        email_resp = self.client.post(
            reverse('booking:login'),
            {'username': 'ADMIN@EXAMPLE.COM', 'password': 'admin123'},
        )
        self.assertRedirects(email_resp, reverse('booking:home'))
        self.client.post(reverse('booking:logout'))

        # Login via Django admin site
        admin_resp = self.client.post(
            reverse('admin:login'),
            {'username': 'admin', 'password': 'admin123', 'next': '/admin/'},
        )
        self.assertRedirects(admin_resp, '/admin/')

    def test_seed_data_command_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                call_command('seed_data')
                movie_count = Movie.objects.count()
                theater_count = Theater.objects.count()
                showtime_count = Showtime.objects.count()
                call_command('seed_data')
                self.assertEqual(Movie.objects.count(), movie_count)
                self.assertEqual(Theater.objects.count(), theater_count)
                self.assertEqual(Showtime.objects.count(), showtime_count)
                for movie in Movie.objects.all():
                    self.assertTrue(bool(movie.poster))

    def test_dedicated_stylesheet_is_linked_and_found(self):
        self.assertIsNotNone(finders.find('css/cinema_booking.css'))
        for url in [
            reverse('booking:home'),
            reverse('booking:movie_detail', args=[self.movie.id]),
            reverse('booking:seat_selection', args=[self.showtime.id]),
            reverse('booking:login'),
            reverse('booking:register'),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, '/static/css/cinema_booking.css')
            self.assertNotContains(resp, '/static/css/styles.css')

    def test_admin_showtime_management_pages(self):
        admin_user = User.objects.create_superuser(
            username='admin_showtime',
            email='admin_showtime@example.com',
            password='Password123!',
        )
        self.client.force_login(admin_user)

        list_resp = self.client.get(reverse('admin:booking_showtime_changelist'))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, 'Dune: Part Two')

        upcoming_resp = self.client.get(
            reverse('admin:booking_showtime_changelist'),
            {'upcoming': 'yes'},
        )
        self.assertEqual(upcoming_resp.status_code, 200)
        self.assertContains(upcoming_resp, 'Dune: Part Two')

        add_resp = self.client.get(reverse('admin:booking_showtime_add'))
        self.assertEqual(add_resp.status_code, 200)

        movie_change_resp = self.client.get(
            reverse('admin:booking_movie_change', args=[self.movie.id])
        )
        self.assertEqual(movie_change_resp.status_code, 200)
        self.assertContains(movie_change_resp, 'Showtimes')

    def test_admin_duplicate_showtime_add_shows_clear_validation_error(self):
        admin_user = User.objects.create_superuser(
            username='admin_dup_add',
            email='admin_dup_add@example.com',
            password='Password123!',
        )
        self.client.force_login(admin_user)

        resp = self.client.post(
            reverse('admin:booking_showtime_add'),
            {
                'movie': self.movie.id,
                'theater': self.theater.id,
                'show_date': self.showtime.show_date.strftime('%Y-%m-%d'),
                'show_time': self.showtime.show_time.strftime('%H:%M:%S'),
                'ticket_price': '350.00',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Duplicate showtime:')
        self.assertContains(resp, self.movie.title)
        self.assertContains(resp, self.theater.name)
        self.assertContains(resp, self.showtime.show_date.strftime('%Y-%m-%d'))
        self.assertContains(resp, self.showtime.show_time.strftime('%H:%M'))
        self.assertEqual(Showtime.objects.count(), 1)

    def test_admin_showtime_valid_bulk_edit_and_swap(self):
        admin_user = User.objects.create_superuser(
            username='admin_bulk_ok',
            email='admin_bulk_ok@example.com',
            password='Password123!',
        )
        self.client.force_login(admin_user)

        second_showtime = Showtime.objects.create(
            movie=self.movie,
            theater=self.theater,
            show_date=self.showtime.show_date + timedelta(days=1),
            show_time=time(19, 30),
            ticket_price=Decimal('320.00'),
        )
        changelist_url = reverse('admin:booking_showtime_changelist')

        # Valid bulk edit: swap dates of self.showtime and second_showtime and update prices
        resp = self.client.post(
            changelist_url,
            {
                'form-TOTAL_FORMS': '2',
                'form-INITIAL_FORMS': '2',
                'form-MIN_NUM_FORMS': '0',
                'form-MAX_NUM_FORMS': '1000',
                'form-0-id': str(self.showtime.id),
                'form-0-show_date': second_showtime.show_date.strftime('%Y-%m-%d'),
                'form-0-show_time': self.showtime.show_time.strftime('%H:%M:%S'),
                'form-0-ticket_price': '340.00',
                'form-1-id': str(second_showtime.id),
                'form-1-show_date': self.showtime.show_date.strftime('%Y-%m-%d'),
                'form-1-show_time': second_showtime.show_time.strftime('%H:%M:%S'),
                'form-1-ticket_price': '360.00',
                '_save': 'Save',
            },
        )
        self.assertEqual(resp.status_code, 302)
        orig_date = self.showtime.show_date
        swapped_date = second_showtime.show_date
        self.showtime.refresh_from_db()
        second_showtime.refresh_from_db()
        self.assertEqual(self.showtime.show_date, swapped_date)
        self.assertEqual(self.showtime.ticket_price, Decimal('340.00'))
        self.assertEqual(second_showtime.show_date, orig_date)
        self.assertEqual(second_showtime.ticket_price, Decimal('360.00'))

    def test_admin_showtime_conflicting_bulk_edit_prevented_gracefully(self):
        admin_user = User.objects.create_superuser(
            username='admin_bulk_dup',
            email='admin_bulk_dup@example.com',
            password='Password123!',
        )
        self.client.force_login(admin_user)

        second_showtime = Showtime.objects.create(
            movie=self.movie,
            theater=self.theater,
            show_date=self.showtime.show_date + timedelta(days=1),
            show_time=time(19, 30),
            ticket_price=Decimal('320.00'),
        )
        other_movie_showtime = Showtime.objects.create(
            movie=self.other_movie,
            theater=self.theater,
            show_date=self.showtime.show_date + timedelta(days=2),
            show_time=time(21, 0),
            ticket_price=Decimal('250.00'),
        )
        changelist_url = reverse('admin:booking_showtime_changelist')

        # Conflict within the same changelist formset page
        conflict_same_page = self.client.post(
            changelist_url,
            {
                'form-TOTAL_FORMS': '3',
                'form-INITIAL_FORMS': '3',
                'form-MIN_NUM_FORMS': '0',
                'form-MAX_NUM_FORMS': '1000',
                'form-0-id': str(self.showtime.id),
                'form-0-show_date': second_showtime.show_date.strftime('%Y-%m-%d'),
                'form-0-show_time': second_showtime.show_time.strftime('%H:%M:%S'),
                'form-0-ticket_price': '300.00',
                'form-1-id': str(second_showtime.id),
                'form-1-show_date': second_showtime.show_date.strftime('%Y-%m-%d'),
                'form-1-show_time': second_showtime.show_time.strftime('%H:%M:%S'),
                'form-1-ticket_price': '320.00',
                'form-2-id': str(other_movie_showtime.id),
                'form-2-show_date': other_movie_showtime.show_date.strftime('%Y-%m-%d'),
                'form-2-show_time': other_movie_showtime.show_time.strftime('%H:%M:%S'),
                'form-2-ticket_price': '250.00',
                '_save': 'Save',
            },
        )
        self.assertEqual(conflict_same_page.status_code, 200)
        self.assertContains(conflict_same_page, 'Duplicate showtime:')
        self.assertContains(conflict_same_page, self.movie.title)
        self.assertContains(conflict_same_page, self.theater.name)
        self.assertContains(conflict_same_page, second_showtime.show_date.strftime('%Y-%m-%d'))
        self.assertContains(conflict_same_page, second_showtime.show_time.strftime('%H:%M'))

        # Verify database record was not altered
        orig_date = self.showtime.show_date
        self.showtime.refresh_from_db()
        self.assertEqual(self.showtime.show_date, orig_date)

        # Conflict with a DB record excluded from the filtered changelist page
        filtered_url = f'{changelist_url}?movie__id__exact={self.movie.id}&show_date={self.showtime.show_date:%Y-%m-%d}'
        conflict_off_page = self.client.post(
            filtered_url,
            {
                'form-TOTAL_FORMS': '1',
                'form-INITIAL_FORMS': '1',
                'form-MIN_NUM_FORMS': '0',
                'form-MAX_NUM_FORMS': '1000',
                'form-0-id': str(self.showtime.id),
                'form-0-show_date': second_showtime.show_date.strftime('%Y-%m-%d'),
                'form-0-show_time': second_showtime.show_time.strftime('%H:%M:%S'),
                'form-0-ticket_price': '300.00',
                '_save': 'Save',
            },
        )
        self.assertEqual(conflict_off_page.status_code, 200)
        self.assertContains(conflict_off_page, 'Duplicate showtime:')
        self.assertContains(conflict_off_page, self.movie.title)
        self.showtime.refresh_from_db()
        self.assertEqual(self.showtime.show_date, orig_date)

    def test_admin_movie_inline_rejects_duplicate_showtime(self):
        admin_user = User.objects.create_superuser(
            username='admin_inline_dup',
            email='admin_inline_dup@example.com',
            password='Password123!',
        )
        self.client.force_login(admin_user)

        movie_change_url = reverse('admin:booking_movie_change', args=[self.movie.id])
        resp = self.client.post(
            movie_change_url,
            {
                'title': self.movie.title,
                'description': self.movie.description,
                'genre': self.movie.genre,
                'language': self.movie.language,
                'duration_mins': str(self.movie.duration_mins),
                'rating': str(self.movie.rating),
                'release_date': self.movie.release_date.strftime('%Y-%m-%d'),
                'poster_url': self.movie.poster_url,
                'showtimes-TOTAL_FORMS': '2',
                'showtimes-INITIAL_FORMS': '1',
                'showtimes-MIN_NUM_FORMS': '0',
                'showtimes-MAX_NUM_FORMS': '1000',
                'showtimes-0-id': str(self.showtime.id),
                'showtimes-0-movie': str(self.movie.id),
                'showtimes-0-theater': str(self.theater.id),
                'showtimes-0-show_date': self.showtime.show_date.strftime('%Y-%m-%d'),
                'showtimes-0-show_time': self.showtime.show_time.strftime('%H:%M:%S'),
                'showtimes-0-ticket_price': str(self.showtime.ticket_price),
                'showtimes-1-id': '',
                'showtimes-1-movie': str(self.movie.id),
                'showtimes-1-theater': str(self.theater.id),
                'showtimes-1-show_date': self.showtime.show_date.strftime('%Y-%m-%d'),
                'showtimes-1-show_time': self.showtime.show_time.strftime('%H:%M:%S'),
                'showtimes-1-ticket_price': '350.00',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Duplicate showtime:')
        self.assertEqual(Showtime.objects.count(), 1)
