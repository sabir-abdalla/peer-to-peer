from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q

from webapps2024.money import PENNY


class Currency(models.TextChoices):

    GBP = "GBP", "GB Pounds (£)"
    USD = "USD", "US Dollars ($)"
    EUR = "EUR", "Euros (€)"


class User(AbstractUser):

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
        return self.get_full_name() or self.username

    @property
    def is_administrator(self) -> bool:
        return bool(self.is_staff)

    @property
    def currency(self) -> str:
        account = getattr(self, "account", None)
        return account.currency if account else Currency.GBP

    @property
    def balance(self) -> Decimal:
        account = getattr(self, "account", None)
        return account.balance if account else Decimal("0.00")


class Account(models.Model):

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
        if amount <= 0:
            raise ValueError("Credit amount must be positive.")
        self.balance = (self.balance + amount).quantize(PENNY)

    def debit(self, amount: Decimal) -> None:
        if amount <= 0:
            raise ValueError("Debit amount must be positive.")
        if amount > self.balance:
            raise ValueError("Insufficient funds.")
        self.balance = (self.balance - amount).quantize(PENNY)
