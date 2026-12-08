from __future__ import annotations

from decimal import Decimal

from django import forms

from register.models import User
from webapps2024.money import MAX_AMOUNT, PENNY, format_money


_AMOUNT_WIDGET_ATTRS = {
    "placeholder": "0.00",
    "inputmode": "decimal",
    "step": "0.01",
    "min": "0.01",
    "autocomplete": "off",
}


def _find_user_by_email(email: str) -> User | None:
    return User.objects.filter(email__iexact=email.strip()).first()


class PaymentForm(forms.Form):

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
