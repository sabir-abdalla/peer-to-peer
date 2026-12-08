from __future__ import annotations

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from .models import Currency, User


CURRENCY_HELP_TEXT = (
    "Every new account starts with the £1,000.00 GB Pound baseline converted "
    "into the currency you choose. The currency is fixed once the account has "
    "been created."
)

FIELD_ORDER = [
    "username",
    "first_name",
    "last_name",
    "email",
    "currency",
    "password1",
    "password2",
]


class _BaseRegistrationForm(UserCreationForm):

    first_name = forms.CharField(
        max_length=150,
        required=True,
        label="First name",
        widget=forms.TextInput(attrs={"placeholder": "Ada"}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=True,
        label="Last name",
        widget=forms.TextInput(attrs={"placeholder": "Lovelace"}),
    )
    email = forms.EmailField(
        required=True,
        label="Email address",
        widget=forms.EmailInput(
            attrs={"placeholder": "ada@example.com", "autocomplete": "email"}
        ),
    )
    currency = forms.ChoiceField(
        choices=Currency.choices,
        initial=Currency.GBP,
        label="Account currency",
        help_text=CURRENCY_HELP_TEXT,
    )

    field_order = FIELD_ORDER

    class Meta(UserCreationForm.Meta):
        """Create a :class:`~register.models.User` from these model fields."""

        model = User
        fields = ("username", "first_name", "last_name", "email")
        widgets = {
            "username": forms.TextInput(
                attrs={"placeholder": "ada_lovelace", "autocomplete": "username"}
            ),
            "first_name": forms.TextInput(attrs={"placeholder": "Ada"}),
            "last_name": forms.TextInput(attrs={"placeholder": "Lovelace"}),
            "email": forms.EmailInput(
                attrs={"placeholder": "ada@example.com", "autocomplete": "email"}
            ),
        }

    def clean_email(self) -> str:
        email: str = self.cleaned_data["email"]
        duplicates = User.objects.filter(email__iexact=email)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError(
                "An account with this email address already exists.",
                code="email_taken",
            )
        return email

    def _prepare_user(self, user: User) -> User:
        user.initial_currency = self.cleaned_data["currency"]
        return user


class RegistrationForm(_BaseRegistrationForm):

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        self._prepare_user(user)
        if commit:
            user.save()
        return user


class AdminRegistrationForm(_BaseRegistrationForm):

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        self._prepare_user(user)
        user.is_staff = True
        user.is_superuser = True
        if commit:
            user.save()
        return user


class LoginForm(AuthenticationForm):


    username = forms.CharField(
        label="Username",
        widget=forms.TextInput(
            attrs={
                "autofocus": True,
                "autocomplete": "username",
                "placeholder": "ada_lovelace",
            }
        ),
    )
