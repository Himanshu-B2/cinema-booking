from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User


class RegisterForm(UserCreationForm):
    """Registration form with required unique email and styled widgets."""

    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-input')

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('A user with that username already exists.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email address already exists.')
        return email


class StyledAuthenticationForm(AuthenticationForm):
    """Login form supporting username or email with consistent CSS classes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        username_field = self.fields['username']
        username_field.label = 'Username or Email'
        username_field.max_length = 254
        username_field.widget.attrs['maxlength'] = '254'
        username_field.widget.attrs.setdefault('placeholder', 'Enter username or email')
        self.fields['password'].widget.attrs.setdefault('placeholder', 'Enter password')
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-input')
