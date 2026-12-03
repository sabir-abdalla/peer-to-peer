"""
Forms for sending money and for requesting money from another user.

Both forms resolve the counterparty from an email address, because the
specification uses the registered email as the way to address another user.
The lookup is case-insensitive (``alice@example.com`` and
``Alice@Example.com`` are the same account) and rejects unknown addresses and
transactions with oneself before the view or service layer is reached.

The form instances are bound to the signed-in user through the mandatory
``user`` keyword argument.  That lets :class:`PaymentForm` display the payer's
available balance in validation errors and stops a form from being rendered
without knowing whose money it is about to move.
"""

from __future__ import annotations

from decimal import Decimal

from django import forms

from register.models import User
from webapps2024.money import MAX_AMOUNT, PENNY, format_money

#: Shared widget attributes that give mobile browsers a numeric keypad.
_AMOUNT_WIDGET_ATTRS = {
    "placeholder": "0.00",
    "inputmode": "decimal",
    "step": "0.01",
    "min": "0.01",
    "autocomplete": "off",
}


def _find_user_by_email(email: str) -> User | None:
    """Return the user whose email matches ``email`` case-insensitively."""
    return User.objects.filter(email__iexact=email.strip()).first()


class PaymentForm(forms.Form):
    """
    A direct payment from the signed-in user to another registered user.

    Validation rules:

    * the recipient's email must belong to an existing user;
    * the recipient must not be the payer;
    * the amount must be a positive two-decimal value within the model's
      limits and must not exceed the payer's current balance.

    The resolved recipient is exposed as :attr:`recipient` once the form has
    been cleaned, so the view never has to repeat the lookup (and cannot act
    on a different account than the one that was validated).
    """

    recipient_email = forms.EmailField(
        label="Recipient's email",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "alice@example.com",
                "autocomplete": "email",
                "autofocus": True,
            }
        ),
        help_text="The email address the recipient registered with.",
    )
    amount = forms.DecimalField(
        label="Amount",
        max_digits=12,
        decimal_places=2,
        min_value=PENNY,
        max_value=MAX_AMOUNT,
        widget=forms.NumberInput(attrs=_AMOUNT_WIDGET_ATTRS),
    )
    note = forms.CharField(
        label="Note (optional)",
        required=False,
        max_length=255,
        widget=forms.TextInput(
            attrs={"placeholder": "What is this payment for?", "autocomplete": "off"}
        ),
    )

    def __init__(self, *args, user: User | None = None, **kwargs) -> None:
        """
        Bind the form to the user whose money will be moved.

        Args:
            user: The payer.  Required: a payment form without a payer cannot
                validate a balance or self-payment.

        Raises:
            ValueError: if ``user`` is not supplied.
        """
        if user is None:
            raise ValueError("PaymentForm requires the user making the payment.")
        self.user = user
        self.recipient: User | None = None
        super().__init__(*args, **kwargs)
        self.fields["amount"].label = f"Amount ({user.currency})"
        self.fields["amount"].help_text = (
            f"Money leaves your account in {user.currency} and is converted "
            "for the recipient if their account uses another currency."
        )

    def clean_recipient_email(self) -> str:
        """Resolve the recipient and reject unknown or self addresses."""
        email = self.cleaned_data["recipient_email"]
        recipient = _find_user_by_email(email)
        if recipient is None:
            raise forms.ValidationError(
                "No account is registered with that email address."
            )
        if recipient.pk == self.user.pk:
            raise forms.ValidationError("You cannot pay yourself.")
        self.recipient = recipient
        return recipient.email

    def clean(self) -> dict:
        """Reject an amount larger than the payer's available balance."""
        cleaned_data = super().clean()
        amount: Decimal | None = cleaned_data.get("amount")
        if amount is not None:
            balance = self.user.balance
            if amount > balance:
                self.add_error(
                    "amount",
                    "That is more than your available balance of "
                    f"{format_money(balance, self.user.currency)}.",
                )
        return cleaned_data


class PaymentRequestForm(forms.Form):
    """
    A request for money sent by the signed-in user to another user.

    The request amount is expressed in the *requester's* currency.  No balance
    check is made here: the requester is not spending anything, and the target
    may prefer to reject the request instead of paying it.
    """

    target_email = forms.EmailField(
        label="Their email",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "alice@example.com",
                "autocomplete": "email",
                "autofocus": True,
            }
        ),
        help_text="The email address of the user you are asking for money.",
    )
    amount = forms.DecimalField(
        label="Amount",
        max_digits=12,
        decimal_places=2,
        min_value=PENNY,
        max_value=MAX_AMOUNT,
        widget=forms.NumberInput(attrs=_AMOUNT_WIDGET_ATTRS),
    )
    note = forms.CharField(
        label="Note (optional)",
        required=False,
        max_length=255,
        widget=forms.TextInput(
            attrs={"placeholder": "What is this request for?", "autocomplete": "off"}
        ),
    )

    def __init__(self, *args, user: User | None = None, **kwargs) -> None:
        """
        Bind the form to the user making the request.

        Args:
            user: The requester.  Required so self-requests can be rejected.

        Raises:
            ValueError: if ``user`` is not supplied.
        """
        if user is None:
            raise ValueError("PaymentRequestForm requires the requesting user.")
        self.user = user
        self.target: User | None = None
        super().__init__(*args, **kwargs)
        self.fields["amount"].label = f"Amount ({user.currency})"
        self.fields["amount"].help_text = (
            f"The request is made in your currency ({user.currency}); the payer "
            "is charged the equivalent in theirs."
        )

    def clean_target_email(self) -> str:
        """Resolve the target and reject unknown or self addresses."""
        email = self.cleaned_data["target_email"]
        target = _find_user_by_email(email)
        if target is None:
            raise forms.ValidationError(
                "No account is registered with that email address."
            )
        if target.pk == self.user.pk:
            raise forms.ValidationError("You cannot request money from yourself.")
        self.target = target
        return target.email
