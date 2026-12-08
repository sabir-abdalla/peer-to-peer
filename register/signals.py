from __future__ import annotations

import logging
from decimal import Decimal

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from restapi.client import convert_currency

from .models import Account, User

logger = logging.getLogger(__name__)


def opening_balance(currency: str) -> Decimal:
    baseline = Decimal(str(settings.INITIAL_BALANCE_GBP))
    if currency == "GBP":
        return baseline
    return convert_currency(baseline, "GBP", currency)


@receiver(post_save, sender=User, dispatch_uid="register.create_account_for_user")
def create_account_for_user(sender, instance: User, created: bool, **kwargs) -> None:
    if not created:
        return
    if Account.objects.filter(user=instance).exists():
        return

    currency = getattr(instance, "initial_currency", None) or "GBP"
    account = Account.objects.create(
        user=instance,
        currency=currency,
        balance=opening_balance(currency),
    )
    logger.info(
        "Created %s account for user %s with opening balance %s",
        account.currency,
        instance.username,
        account.balance,
    )
