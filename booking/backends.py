from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailOrUsernameBackend(ModelBackend):
    """Authenticate users by username or email (case-insensitive, trimmed)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        UserModel = get_user_model()
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)
        if not isinstance(username, str) or password is None:
            return None

        identifier = username.strip()
        if not identifier:
            return None

        # Prefer username matches before email matches if both ever collide.
        username_matches = list(
            UserModel._default_manager.filter(username__iexact=identifier).order_by('id')
        )
        email_matches = list(
            UserModel._default_manager.filter(
                Q(email__iexact=identifier) & ~Q(username__iexact=identifier)
            ).order_by('id')
        )
        candidates = username_matches + email_matches

        if not candidates:
            # Run the default password hasher once to reduce timing differences.
            UserModel().set_password(password)
            return None

        for user in candidates:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        return None
