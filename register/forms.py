"""
Forms for registration and administrator provisioning.

Two forms live here:

``RegistrationForm``
    The public sign-up form.  The specification requires a username, a first and
    a last name, an e-mail address, a password and an account currency at
    registration time.  The e-mail address is unique because it is the
    identifier other users quote when paying somebody.
``AdminRegistrationForm``
    The form an existing administrator uses to create further administrators.
    It collects exactly the same data and additionally marks the new account as
    staff and superuser.

Both forms pass the chosen currency to the ``post_save`` signal in
:mod:`register.signals` through the transient ``User.initial_currency``
attribute.  The signal is then responsible for creating the matching
:class:`~register.models.Account` with the converted opening balance, so no code
path can produce a user without an account.
"""

from __future__ import annotations

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from .models import Currency, User

#: Help text shown under the currency selector on both registration forms.
CURRENCY_HELP_TEXT = (
    "Every new account starts with the £1,000.00 GB Pound baseline converted "
    "into the currency you choose. The currency is fixed once the account has "
    "been created."
)

#: The field order required by the specification and used by both forms.
#: ``currency`` deliberately sits before the two password fields.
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
    """
    Fields and validation shared by the public and the administrator form.

    The two forms capture identical data; only the privileges granted to the
    resulting user differ, so the shared behaviour (required names, unique
    e-mail address, currency field and field order) is defined once here.
    """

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
        # The label is the field's real name; the placeholder only illustrates
        # the expected format, so the form is understandable with or without
        # it.  Password fields deliberately have no placeholder: Django's help
        # text and validators explain them better than an example would.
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
        """
        Reject an e-mail address that is already registered.

        The model field is ``unique=True``, which would already reject an exact
        duplicate, but that check is case-sensitive on SQLite and Django's
        message is terse.  Checking ``iexact`` here means ``Alice@Example.com``
        cannot register alongside ``alice@example.com``, and the user sees a
        friendly explanation instead of a database-level error.
        """
        email: str = self.cleaned_data["email"]
        duplicates = User.objects.filter(email__iexact=email)
        if self.instance.pk:
            # An existing instance may keep its own address when edited.
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError(
                "An account with this email address already exists.",
                code="email_taken",
            )
        return email

    def _prepare_user(self, user: User) -> User:
        """
        Attach the selected currency before the user row is inserted.

        The ``post_save`` signal in :mod:`register.signals` reads
        ``initial_currency`` while creating the account, so this attribute must
        be set *before* ``user.save()`` is called.
        """
        user.initial_currency = self.cleaned_data["currency"]
        return user


class RegistrationForm(_BaseRegistrationForm):
    """
    Public registration form required by the specification.

    The view that uses this form is one of the few pages reachable without
    authentication.  It inherits Django's password hashing and password
    validators from :class:`~django.contrib.auth.forms.UserCreationForm`; the
    saved :class:`~register.models.User` starts with ``is_staff=False`` so a
    self-registered user can never reach the administrator area.
    """

    def save(self, commit: bool = True) -> User:
        """
        Create the user, whose account the signal then opens.

        The selected currency is written to ``initial_currency`` before the row
        is inserted so the account is created with the right currency and the
        converted ``£1,000.00`` baseline.
        """
        user = super().save(commit=False)
        self._prepare_user(user)
        if commit:
            user.save()
        return user


class AdminRegistrationForm(_BaseRegistrationForm):
    """
    Form used by an existing administrator to create another administrator.

    Only administrators reach this form: the view that renders it lives behind
    :func:`register.decorators.admin_required`, which answers anonymous visitors
    with a redirect to the login page and signed-in non-staff users with
    ``403 Forbidden``.  The form itself only grants the privileges; it does not
    decide who may submit it.
    """

    def save(self, commit: bool = True) -> User:
        """
        Create a staff, superuser account with the selected currency.

        The new administrator receives the same opening balance as any other
        user; ``is_staff`` and ``is_superuser`` are what grant access to the
        restricted administrator pages.
        """
        user = super().save(commit=False)
        self._prepare_user(user)
        user.is_staff = True
        user.is_superuser = True
        if commit:
            user.save()
        return user


class LoginForm(AuthenticationForm):
    """
    Sign-in form with an example username.

    Django's own ``AuthenticationForm`` already validates the credentials and
    produces a deliberately vague error message, so only the widget changes: the
    placeholder shows the *format* of a username while the visible label remains
    "Username".
    """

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
