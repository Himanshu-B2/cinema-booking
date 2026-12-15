from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import StyledAuthenticationForm

app_name = 'booking'

urlpatterns = [
    path('', views.home, name='home'),
    path('movies/<int:movie_id>/', views.movie_detail, name='movie_detail'),
    path('showtimes/<int:showtime_id>/seats/', views.seat_selection, name='seat_selection'),
    path('api/showtimes/<int:showtime_id>/booked-seats/', views.showtime_booked_seats_api, name='booked_seats_api'),
    path('showtimes/<int:showtime_id>/checkout/', views.checkout, name='checkout'),
    path('bookings/<str:reference>/', views.booking_confirmation, name='booking_confirmation'),
    path('bookings/<str:reference>/cancel/', views.cancel_booking, name='cancel_booking'),
    path('my-bookings/', views.my_bookings, name='my_bookings'),
    path('register/', views.register_view, name='register'),
    path(
        'login/',
        auth_views.LoginView.as_view(
            template_name='registration/login.html',
            authentication_form=StyledAuthenticationForm,
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
]
