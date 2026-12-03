"""
Signals that keep every user in step with an online account.

The specification says that each user owns exactly one account.  Creating the
account automatically (rather than only inside the registration view) means
that accounts exist for users created by an administrator, by the data
migration that seeds ``admin1``, or from the Django shell - there is no code
path that can produce a user without an account.
"""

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
    """
    Return the opening balance for ``currency``.

    The baseline is ``settings.INITIAL_BALANCE_GBP`` in GB Pounds; other
    currencies receive the converted amount, obtained from the conversion
    service (with a local fallback if the service is unreachable).
    """
    baseline = Decimal(str(settings.INITIAL_BALANCE_GBP))
    if currency == "GBP":
        return baseline
    return convert_currency(baseline, "GBP", currency)


@receiver(post_save, sender=User, dispatch_uid="register.create_account_for_user")
def create_account_for_user(sender, instance: User, created: bool, **kwargs) -> None:
    """Give every new user exactly one account."""
    if not created:
        return
    if Account.objects.filter(user=instance).exists():
        return
    # A registration form may state the currency before the user is saved by
    # setting ``initial_currency`` on the instance; otherwise GBP is used.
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
