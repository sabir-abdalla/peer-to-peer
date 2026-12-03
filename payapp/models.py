"""
Data access layer for payments, payment requests and notifications.

The ledger is append-only: a :class:`Transaction` is written once, when money
actually moves, and is never edited or deleted.  A :class:`PaymentRequest` is a
separate object because it records an *intention* that may be accepted or
rejected; accepting one creates the transaction and links the two together.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from register.models import Currency


def _reference() -> str:
    """Return a short, unique, human friendly transaction reference."""
    return uuid.uuid4().hex[:10].upper()


class Transaction(models.Model):
    """
    A completed transfer between two accounts.

    Money leaves ``sender`` in the sender's currency and arrives at
    ``recipient`` in the recipient's currency, so both the debited amount and
    the credited amount (together with the exchange rate used) are stored.  The
    pair of columns keeps the ledger self-explanatory years later, when the
    static exchange rates may have changed.
    """

    reference = models.CharField(
        max_length=12,
        unique=True,
        default=_reference,
        editable=False,
        help_text="Short reference shown to the user.",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_transactions",
        help_text="User the money came from.",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_transactions",
        help_text="User the money went to.",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Amount debited from the sender, in the sender's currency.",
    )
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        help_text="Currency of the sender's account.",
    )
    converted_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Amount credited to the recipient, in the recipient's currency.",
    )
    converted_currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        help_text="Currency of the recipient's account.",
    )
    rate = models.DecimalField(
        max_digits=18,
        decimal_places=8,
        default=Decimal("1"),
        help_text="Exchange rate applied (sender currency -> recipient currency).",
    )
    note = models.CharField(
        max_length=255,
        blank=True,
        help_text="Optional message from the sender.",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("sender", "-created_at"), name="tx_sender_recent"),
            models.Index(
                fields=("recipient", "-created_at"), name="tx_recipient_recent"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="transaction_amount_positive"
            ),
            models.CheckConstraint(
                condition=Q(converted_amount__gt=0),
                name="transaction_converted_amount_positive",
            ),
        ]
        verbose_name = "transaction"
        verbose_name_plural = "transactions"

    def __str__(self) -> str:
        return (
            f"{self.reference}: {self.sender} paid {self.amount} {self.currency} "
            f"to {self.recipient}"
        )


class PaymentRequest(models.Model):
    """
    A request for money from one registered user to another.

    The request captures the amount in the *requester's* currency.  When the
    target pays, the payment service converts the amount into the target's
    currency exactly like a normal payment.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payment_requests_sent",
        help_text="User who would like to be paid.",
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payment_requests_received",
        help_text="User who is asked to pay.",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Amount requested, in the requester's currency.",
    )
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        help_text="Currency of the requester's account.",
    )
    note = models.CharField(
        max_length=255,
        blank=True,
        help_text="Optional reason for the request.",
    )
    status = models.CharField(
        max_length=9,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    settled_transaction = models.OneToOneField(
        Transaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="settled_request",
        help_text="The payment that settled this request, if any.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("target", "status"), name="request_target_status"),
            models.Index(
                fields=("requester", "status"), name="request_requester_status"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="request_amount_positive"
            ),
        ]
        verbose_name = "payment request"
        verbose_name_plural = "payment requests"

    def __str__(self) -> str:
        return (
            f"{self.requester} requested {self.amount} {self.currency} "
            f"from {self.target} ({self.get_status_display()})"
        )

    @property
    def is_pending(self) -> bool:
        """True while the request can still be paid or rejected."""
        return self.status == self.Status.PENDING


class Notification(models.Model):
    """A short, per-user message about something that happened to them."""

    class Level(models.TextChoices):
        INFO = "info", "Information"
        SUCCESS = "success", "Success"
        WARNING = "warning", "Warning"
        DANGER = "danger", "Alert"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        help_text="User who receives this notification.",
    )
    message = models.CharField(max_length=255)
    level = models.CharField(
        max_length=8, choices=Level.choices, default=Level.INFO
    )
    url = models.CharField(
        max_length=200,
        blank=True,
        help_text="Optional relative URL the notification links to.",
    )
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("user", "is_read"), name="notification_user_unread"),
        ]
        verbose_name = "notification"
        verbose_name_plural = "notifications"

    def __str__(self) -> str:
        return f"{self.user}: {self.message}"
