"""
Payment business logic: the ACID heart of the service.

Every operation that moves money lives here rather than in a view, so the
atomicity, locking and notification rules are written once and can be tested
without going through the web layer.  Both public operations run inside
Django's :func:`~django.db.transaction.atomic` block, which means that either
the balance updates *and* the ledger row *and* the notifications are all
committed, or nothing at all is.

Locking strategy
----------------
A transfer touches two account rows.  If two users pay each other at the same
moment, two transactions could otherwise take the same two row locks in the
opposite order and deadlock.  :func:`execute_payment` therefore selects both
accounts with ``select_for_update()`` and orders the query by the users'
primary keys, so every transfer in the system acquires row locks in the same
deterministic order.  The accounts are re-read from the database *after* the
locks are taken, which also prevents a lost update caused by a stale
``User.balance`` value cached on an object earlier in the request.

Currency conversion
-------------------
The specification requires conversion to happen through the REST service, so
the business layer always calls :mod:`restapi.client` rather than doing the
arithmetic itself.  That module talks HTTP to the conversion service and
falls back to the same hard-coded rate table when the service is unavailable.
"""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.urls import reverse

from register.models import Account, User
from restapi.client import convert_currency, get_rate
from webapps2024.money import AmountError, format_money, parse_amount, quantize_money

from .models import Notification, PaymentRequest, Transaction

__all__ = [
    "PaymentError",
    "create_notification",
    "execute_payment",
    "respond_to_request",
]


class PaymentError(Exception):
    """
    A payment could not be completed.

    The message is deliberately user-safe: views show it verbatim in a flash
    message, so it must never contain internal identifiers, SQL or tracebacks.
    """


def create_notification(
    user: User,
    message: str,
    level: str = "info",
    url: str = "",
) -> Notification:
    """
    Create one notification for ``user`` and return it.

    Args:
        user: The recipient of the notification.
        message: Short human-readable text (truncated to the field length).
        level: One of the :class:`~payapp.models.Notification.Level` values;
            an unknown value falls back to ``info`` rather than raising, so a
            typo in a notification can never abort a payment.
        url: Optional relative URL the notification links to.
    """
    valid_levels = {choice for choice in Notification.Level.values}
    if level not in valid_levels:
        level = Notification.Level.INFO
    return Notification.objects.create(
        user=user,
        message=message[:255],
        level=level,
        url=url[:200],
    )


def _locked_accounts_for(sender: User, recipient: User) -> dict[int, Account]:
    """
    Lock and return both parties' accounts, keyed by user id.

    The rows are locked with ``select_for_update()`` in ascending user-pk
    order.  A consistent order is what prevents the classic deadlock in which
    A→B locks A then B while B→A locks B then A.

    Raises:
        PaymentError: if either account is missing.
    """
    user_ids = sorted({sender.pk, recipient.pk})
    accounts = {
        account.user_id: account
        for account in Account.objects.select_for_update()
        .filter(user_id__in=user_ids)
        .order_by("user_id")
    }
    if len(accounts) != len(user_ids):
        raise PaymentError(
            "One of the accounts needed for this payment no longer exists."
        )
    return accounts


@transaction.atomic
def execute_payment(
    sender: User,
    recipient: User,
    amount: Decimal | str | int,
    note: str = "",
    *,
    credited_amount: Decimal | None = None,
) -> Transaction:
    """
    Transfer ``amount`` from ``sender`` to ``recipient`` and record it.

    ``amount`` is expressed in the sender's currency; the recipient is
    credited the converted amount in their own currency.  The row is locked
    and re-read before the balance check, so two concurrent payments can never
    both spend the same money.

    Args:
        sender: User paying the money.
        recipient: User receiving the money.
        amount: Positive amount in the sender's currency.
        note: Optional message stored on the ledger row.
        credited_amount: Normally ``None``, in which case the credited amount
            is obtained from the conversion service.  Payment-request
            settlement passes the requested amount here so the requester
            receives *exactly* what was asked for, even when rounding the
            actor's equivalent debit would otherwise move the credited figure
            by a penny.

    Returns:
        The committed :class:`~payapp.models.Transaction` row.

    Raises:
        PaymentError: If the sender and recipient are the same person, the
            amount is not a positive two-decimal value, the sender cannot
            afford it, or the conversion fails.
    """
    if sender.pk is None or recipient.pk is None:
        raise PaymentError("Both accounts must exist before a payment can be made.")
    if sender.pk == recipient.pk:
        raise PaymentError("You cannot send a payment to yourself.")

    try:
        value = parse_amount(amount)
    except AmountError as exc:
        raise PaymentError(str(exc)) from exc

    locked = _locked_accounts_for(sender, recipient)
    sender_account = locked[sender.pk]
    recipient_account = locked[recipient.pk]

    # Authoritative balance check: the account row was just read under lock.
    if value > sender_account.balance:
        raise PaymentError(
            "Insufficient funds: your available balance is "
            f"{format_money(sender_account.balance, sender_account.currency)}."
        )

    try:
        rate = get_rate(sender_account.currency, recipient_account.currency)
        if credited_amount is None:
            credited = convert_currency(
                value, sender_account.currency, recipient_account.currency
            )
        else:
            credited = quantize_money(credited_amount)
    except (AmountError, ValueError) as exc:
        raise PaymentError(
            "The currency conversion could not be completed. Please try again."
        ) from exc

    if credited <= 0:
        raise PaymentError(
            "The amount is too small to convert into the recipient's currency."
        )

    # Both balances are changed in memory first, then persisted in the same
    # atomic block as the ledger row below.
    sender_account.debit(value)
    recipient_account.credit(credited)
    sender_account.save(update_fields=["balance"])
    recipient_account.save(update_fields=["balance"])

    ledger_entry = Transaction.objects.create(
        sender=sender,
        recipient=recipient,
        amount=value,
        currency=sender_account.currency,
        converted_amount=credited,
        converted_currency=recipient_account.currency,
        rate=rate,
        note=(note or "").strip()[:255],
    )

    # Notifications are part of the same transaction: if anything above rolls
    # back, the users are never told about a payment that did not happen.
    create_notification(
        sender,
        f"You sent {format_money(value, sender_account.currency)} to "
        f"{recipient.full_name} ({recipient.email}).",
        level=Notification.Level.SUCCESS,
        url=reverse("payapp:transactions"),
    )
    create_notification(
        recipient,
        f"You received {format_money(credited, recipient_account.currency)} from "
        f"{sender.full_name} ({sender.email}).",
        level=Notification.Level.SUCCESS,
        url=reverse("payapp:transactions"),
    )
    return ledger_entry


@transaction.atomic
def respond_to_request(
    payment_request: PaymentRequest,
    actor: User,
    action: str,
) -> PaymentRequest:
    """
    Pay or reject a pending payment request on behalf of its target.

    Only the request's target may respond, and only while the request is
    pending.  The request row itself is locked so that a double-click or two
    open tabs cannot settle the same request twice.

    For ``action="pay"`` the amount is fixed in the *requester's* currency:
    the actor pays the equivalent in their own currency (obtained from the
    conversion service, e.g. 100 GBP requested from a USD account costs
    127.00 USD), while the requester is credited exactly the requested
    amount.  The normal :func:`execute_payment` path handles the debit,
    credit, ledger row, locking and payment notifications.

    Args:
        payment_request: The request being answered.
        actor: The signed-in user attempting to respond.
        action: ``"pay"`` or ``"reject"`` (case-insensitive).

    Returns:
        The updated request, with ``status`` set to ``PAID`` or ``REJECTED``
        and, for a payment, ``settled_transaction`` linked.

    Raises:
        PaymentError: If the actor is not the target, the request is no longer
            pending, the action is unrecognised, the actor cannot afford the
            equivalent amount, or the conversion/payment fails.
    """
    try:
        request_row = (
            PaymentRequest.objects.select_for_update()
            .select_related("requester", "target")
            .get(pk=payment_request.pk)
        )
    except PaymentRequest.DoesNotExist as exc:
        raise PaymentError("That payment request no longer exists.") from exc

    if request_row.target_id != actor.pk:
        raise PaymentError("You can only respond to payment requests addressed to you.")
    if request_row.status != PaymentRequest.Status.PENDING:
        raise PaymentError(
            "This payment request has already been answered or cancelled."
        )

    normalized_action = (action or "").strip().lower()
    requester = request_row.requester
    request_money = format_money(request_row.amount, request_row.currency)

    if normalized_action == "reject":
        request_row.status = PaymentRequest.Status.REJECTED
        request_row.save(update_fields=["status", "updated_at"])
        create_notification(
            requester,
            f"{actor.full_name} rejected your request for {request_money}.",
            level=Notification.Level.WARNING,
            url=reverse("payapp:transactions"),
        )
        return request_row

    if normalized_action != "pay":
        raise PaymentError("Choose whether to pay or reject this request.")

    # Read the actor's currency and balance fresh; the User instance may have
    # been loaded earlier in the request and its related account cached.
    actor_details = (
        Account.objects.filter(user=actor).values("currency", "balance").first()
    )
    if actor_details is None:
        raise PaymentError("Your account could not be found.")

    actor_currency = actor_details["currency"]
    try:
        sender_amount = convert_currency(
            request_row.amount, request_row.currency, actor_currency
        )
    except (AmountError, ValueError) as exc:
        raise PaymentError(
            "The requested amount could not be converted. Please try again."
        ) from exc

    if sender_amount > actor_details["balance"]:
        raise PaymentError(
            "You do not have enough money to pay this request: it costs "
            f"{format_money(sender_amount, actor_currency)}, but your balance is "
            f"{format_money(actor_details['balance'], actor_currency)}."
        )

    request_note = f"Payment of request #{request_row.pk}"
    if request_row.note:
        request_note = f"{request_note}: {request_row.note}"

    settled = execute_payment(
        actor,
        requester,
        sender_amount,
        note=request_note,
        credited_amount=request_row.amount,
    )

    request_row.status = PaymentRequest.Status.PAID
    request_row.settled_transaction = settled
    request_row.save(update_fields=["status", "settled_transaction", "updated_at"])

    create_notification(
        requester,
        f"{actor.full_name} paid your request for {request_money}.",
        level=Notification.Level.SUCCESS,
        url=reverse("payapp:transactions"),
    )
    return request_row
