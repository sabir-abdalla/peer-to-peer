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


def create_notification(
    user: User,
    message: str,
    level: str = "info",
    url: str = "",
) -> Notification:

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
