"""
Data access layer for user identity and money accounts.

Two models live here:

``User``
    The custom Django user.  The specification requires an email address at
    registration and uses that address as the identifier when one user pays
    another, so ``email`` is unique.
``Account``
    Exactly one per user ("Each user has a single online account").  The
    currency is chosen at registration and never changes afterwards; the
    balance is a two-decimal :class:`~decimal.Decimal` and a database check
    constraint makes a negative balance impossible even if application code
    were to misbehave.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q

from webapps2024.money import PENNY


class Currency(models.TextChoices):
    """The three currencies offered at registration."""

    GBP = "GBP", "GB Pounds (£)"
    USD = "USD", "US Dollars ($)"
    EUR = "EUR", "Euros (€)"


class User(AbstractUser):
    """
    Application user.

    ``username`` remains the login identifier, while ``email`` is unique and is
    used to address payments.  Staff members (``is_staff``) are the
    administrators described by the specification.
    """

    email = models.EmailField(
        "email address",
        unique=True,
        help_text="Used to receive payments. Each account needs its own address.",
    )

    class Meta:
        ordering = ("username",)
        verbose_name = "user"
        verbose_name_plural = "users"

    def __str__(self) -> str:
        return self.username

    @property
    def full_name(self) -> str:
        """Return 'First Last', falling back to the username."""
        return self.get_full_name() or self.username

    @property
    def is_administrator(self) -> bool:
        """True for staff users, who can reach the administrator pages."""
        return bool(self.is_staff)

    @property
    def currency(self) -> str:
        """Currency of this user's account (``GBP`` if the account is missing)."""
        account = getattr(self, "account", None)
        return account.currency if account else Currency.GBP

    @property
    def balance(self) -> Decimal:
        """Current balance (``0`` if the account is missing)."""
        account = getattr(self, "account", None)
        return account.balance if account else Decimal("0.00")


class Account(models.Model):
    """
    A user's single online account.

    Balances are only ever changed through :mod:`payapp.services`, inside a
    database transaction that locks the row, so concurrent transfers cannot
    overspend an account.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="account",
        help_text="The owner of this account.",
    )
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.GBP,
        help_text="Chosen once, at registration.",
    )
    balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Available funds, in the account currency.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("user__username",)
        constraints = [
            models.CheckConstraint(
                condition=Q(balance__gte=0),
                name="account_balance_non_negative",
            )
        ]
        verbose_name = "account"
        verbose_name_plural = "accounts"

    def __str__(self) -> str:
        return f"{self.user.username} ({self.balance:.2f} {self.currency})"

    def credit(self, amount: Decimal) -> None:
        """
        Add ``amount`` to the in-memory balance.

        The caller saves the instance inside a transaction.  Raises
        :class:`ValueError` for a non-positive amount.
        """
        if amount <= 0:
            raise ValueError("Credit amount must be positive.")
        self.balance = (self.balance + amount).quantize(PENNY)

    def debit(self, amount: Decimal) -> None:
        """
        Subtract ``amount`` from the in-memory balance.

        Raises :class:`ValueError` when the amount is not positive or when the
        account does not hold enough money.
        """
        if amount <= 0:
            raise ValueError("Debit amount must be positive.")
        if amount > self.balance:
            raise ValueError("Insufficient funds.")
        self.balance = (self.balance - amount).quantize(PENNY)
