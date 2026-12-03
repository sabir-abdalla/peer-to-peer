"""
Business-logic views for the payment service.

The views are deliberately thin: they validate a form, call the corresponding
function in :mod:`payapp.services` (which owns atomicity, locking and currency
conversion), and then redirect or render.  Keeping the money movement out of
the views means every path that changes a balance gets the same protection.

Context variables are part of the interface contract with the templates and
are listed in ``docs/CONTRACT.md``; the template names below are fixed too.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import OperationalError
from django.db.models import Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from register.decorators import admin_required
from register.forms import AdminRegistrationForm
from register.models import Account, Currency, User
from webapps2024.money import format_money, quantize_money

from .forms import PaymentForm, PaymentRequestForm
from .models import Notification, PaymentRequest, Transaction
from .services import (
    PaymentError,
    create_notification,
    execute_payment,
    respond_to_request,
)

#: Number of rows shown on the dashboard.
_DASHBOARD_ROWS = 5

#: Number of notifications listed on the notifications page.
_NOTIFICATION_ROWS = 50

#: Shown when the database is too busy to start a transaction.
BUSY_MESSAGE = (
    "The payment service is busy right now and the payment was not made. "
    "Please try again."
)

logger = logging.getLogger(__name__)


def _account_for(user: User) -> Account:
    """
    Return ``user``'s account.

    The ``post_save`` signal in :mod:`register.signals` guarantees that every
    user owns an account.  The fallback keeps a half-migrated database from
    turning every page into a 500: an account is created with the model
    defaults (GBP, zero balance) instead.
    """
    account = getattr(user, "account", None)
    if account is None:
        account, _created = Account.objects.get_or_create(user=user)
    return account


@login_required
def dashboard(request: HttpRequest) -> HttpResponse:
    """
    Show the signed-in user's balance, recent activity and totals.

    ``sent_total`` and ``received_total`` are sums of the user's own side of
    each ledger row and are therefore already expressed in the user's
    currency: the sender side records the debit in the sender's currency, the
    recipient side records the credit in the recipient's currency.
    """
    user = request.user
    account = _account_for(user)

    recent_transactions = (
        Transaction.objects.filter(Q(sender=user) | Q(recipient=user))
        .select_related("sender", "recipient")
        .order_by("-created_at", "-id")[:_DASHBOARD_ROWS]
    )
    incoming_requests = (
        PaymentRequest.objects.filter(
            target=user, status=PaymentRequest.Status.PENDING
        )
        .select_related("requester")
        .order_by("-created_at", "-id")[:_DASHBOARD_ROWS]
    )
    recent_notifications = Notification.objects.filter(user=user).order_by(
        "-created_at", "-id"
    )[:_DASHBOARD_ROWS]

    sent_total = quantize_money(
        Transaction.objects.filter(sender=user).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    received_total = quantize_money(
        Transaction.objects.filter(recipient=user).aggregate(
            total=Sum("converted_amount")
        )["total"]
        or Decimal("0.00")
    )

    return render(
        request,
        "payapp/dashboard.html",
        {
            "account": account,
            "recent_transactions": recent_transactions,
            "incoming_requests": incoming_requests,
            "recent_notifications": recent_notifications,
            "sent_total": sent_total,
            "received_total": received_total,
        },
    )


@login_required
def make_payment(request: HttpRequest) -> HttpResponse:
    """
    Send money to another registered user.

    GET renders the form (with an optional ``?amount=`` pre-fill used by the
    "pay this request" button).  A valid POST calls
    :func:`~payapp.services.execute_payment`; a :class:`PaymentError` is shown
    as a flash message and the form is re-rendered with the submitted values
    intact, so the user does not have to retype anything.
    """
    user = request.user
    account = _account_for(user)

    if request.method == "POST":
        form = PaymentForm(request.POST, user=user)
        if form.is_valid():
            try:
                ledger_entry = execute_payment(
                    user,
                    form.recipient,
                    form.cleaned_data["amount"],
                    note=form.cleaned_data.get("note", ""),
                )
            except PaymentError as exc:
                messages.error(request, str(exc))
            except OperationalError:
                # The database refused to start the transaction because another
                # writer held the lock for longer than the busy timeout.  The
                # atomic block rolled back, so nothing was charged; tell the
                # user plainly instead of showing a 500 page.
                logger.exception("Payment could not start: database busy")
                messages.error(request, BUSY_MESSAGE)
            else:
                messages.success(
                    request,
                    "You sent "
                    f"{format_money(ledger_entry.amount, ledger_entry.currency)} "
                    f"to {form.recipient.full_name} ({form.recipient.email}).",
                )
                return redirect("payapp:dashboard")
    else:
        initial: dict[str, str] = {}
        amount = (request.GET.get("amount") or "").strip()
        if amount:
            initial["amount"] = amount
        form = PaymentForm(initial=initial, user=user)

    return render(request, "payapp/pay.html", {"form": form, "account": account})


@login_required
def request_payment(request: HttpRequest) -> HttpResponse:
    """
    Ask another registered user for money.

    A successful POST creates the :class:`~payapp.models.PaymentRequest` and
    immediately notifies the target, whose dashboard badge and notifications
    page link straight to the request detail page.
    """
    user = request.user
    account = _account_for(user)

    if request.method == "POST":
        form = PaymentRequestForm(request.POST, user=user)
        if form.is_valid():
            payment_request = PaymentRequest.objects.create(
                requester=user,
                target=form.target,
                amount=form.cleaned_data["amount"],
                currency=account.currency,
                note=form.cleaned_data.get("note", ""),
            )
            create_notification(
                form.target,
                f"{user.full_name} ({user.email}) requested "
                f"{format_money(payment_request.amount, payment_request.currency)} "
                "from you.",
                level=Notification.Level.INFO,
                url=reverse(
                    "payapp:request_respond", args=[payment_request.pk]
                ),
            )
            messages.success(
                request,
                "You requested "
                f"{format_money(payment_request.amount, payment_request.currency)} "
                f"from {form.target.full_name} ({form.target.email}).",
            )
            return redirect("payapp:dashboard")
    else:
        form = PaymentRequestForm(user=user)

    return render(
        request,
        "payapp/request_payment.html",
        {"form": form, "account": account},
    )


@login_required
def transactions(request: HttpRequest) -> HttpResponse:
    """
    Show the user's complete history: payments sent and received and payment
    requests made and received.

    Every queryset is filtered on the signed-in user, so one user can never
    see another user's ledger rows even if they guess a URL.
    """
    user = request.user
    account = _account_for(user)

    sent = (
        Transaction.objects.filter(sender=user)
        .select_related("sender", "recipient")
        .order_by("-created_at", "-id")
    )
    received = (
        Transaction.objects.filter(recipient=user)
        .select_related("sender", "recipient")
        .order_by("-created_at", "-id")
    )
    requests_sent = (
        PaymentRequest.objects.filter(requester=user)
        .select_related("requester", "target")
        .order_by("-created_at", "-id")
    )
    requests_received = (
        PaymentRequest.objects.filter(target=user)
        .select_related("requester", "target")
        .order_by("-created_at", "-id")
    )

    return render(
        request,
        "payapp/transactions.html",
        {
            "account": account,
            "sent": sent,
            "received": received,
            "requests_sent": requests_sent,
            "requests_received": requests_received,
        },
    )


@login_required
def notifications(request: HttpRequest) -> HttpResponse:
    """List the signed-in user's latest notifications (newest first)."""
    account = _account_for(request.user)
    latest = Notification.objects.filter(user=request.user).order_by(
        "-created_at", "-id"
    )[:_NOTIFICATION_ROWS]
    return render(
        request,
        "payapp/notifications.html",
        {"account": account, "notifications": latest},
    )


@login_required
@require_POST
def notification_read(request: HttpRequest, pk: int) -> HttpResponse:
    """
    Mark one of the signed-in user's notifications as read.

    POST-only: changing state on a GET would allow a link or image to mark
    messages as read behind the user's back.  The ``user=request.user``
    filter makes another user's notification indistinguishable from a
    nonexistent one, so ownership violations produce a 404 rather than a 403
    that would confirm the row exists.
    """
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    return redirect("payapp:notifications")


@login_required
def request_respond(request: HttpRequest, pk: int) -> HttpResponse:
    """
    Show a payment request, then pay or reject it.

    The lookup is restricted to requests whose ``target`` is the signed-in
    user, so a request addressed to somebody else returns 404.  POST accepts
    ``action`` set to ``pay`` or ``reject``; the work is done by
    :func:`~payapp.services.respond_to_request`, and its
    :class:`~payapp.services.PaymentError` is shown as a flash message.
    """
    user = request.user
    payment_request = get_object_or_404(
        PaymentRequest.objects.select_related(
            "requester", "target", "settled_transaction"
        ),
        pk=pk,
        target=user,
    )

    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            updated = respond_to_request(payment_request, user, action)
        except PaymentError as exc:
            messages.error(request, str(exc))
            payment_request.refresh_from_db()
        except OperationalError:
            logger.exception("Payment request could not be settled: database busy")
            messages.error(request, BUSY_MESSAGE)
            payment_request.refresh_from_db()
        else:
            if updated.status == PaymentRequest.Status.PAID:
                messages.success(
                    request,
                    f"You paid {format_money(updated.amount, updated.currency)} "
                    f"to {updated.requester.full_name}.",
                )
            else:
                messages.info(
                    request,
                    f"You rejected {updated.requester.full_name}'s request for "
                    f"{format_money(updated.amount, updated.currency)}.",
                )
            return redirect("payapp:dashboard")

    account = _account_for(user)
    return render(
        request,
        "payapp/request_respond.html",
        {"account": account, "payment_request": payment_request},
    )


@admin_required
def admin_dashboard(request: HttpRequest) -> HttpResponse:
    """
    Administrator overview: money held per currency and platform activity.

    ``totals`` is a mapping of currency code to the sum of every account
    balance in that currency.  All three supported currencies are present,
    even when nobody holds one, so the template can render a stable table.
    """
    accounts = Account.objects.select_related("user").order_by("user__username")

    totals: dict[str, Decimal] = {
        code: Decimal("0.00") for code in Currency.values
    }
    for row in Account.objects.values("currency").annotate(total=Sum("balance")):
        totals[row["currency"]] = quantize_money(row["total"] or Decimal("0.00"))

    recent_transactions = (
        Transaction.objects.select_related("sender", "recipient")
        .order_by("-created_at", "-id")[:10]
    )

    return render(
        request,
        "payapp/admin_dashboard.html",
        {
            "accounts": accounts,
            "totals": totals,
            "transaction_count": Transaction.objects.count(),
            "pending_request_count": PaymentRequest.objects.filter(
                status=PaymentRequest.Status.PENDING
            ).count(),
            "administrator_count": User.objects.filter(is_staff=True).count(),
            "recent_transactions": recent_transactions,
        },
    )


@admin_required
def admin_users(request: HttpRequest) -> HttpResponse:
    """
    List every account, optionally filtered by ``?q=``.

    The search spans username, email, first name and last name so an
    administrator can find a user from whichever detail they have to hand.
    """
    query = (request.GET.get("q") or "").strip()
    accounts = Account.objects.select_related("user").order_by("user__username")
    if query:
        accounts = accounts.filter(
            Q(user__username__icontains=query)
            | Q(user__email__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
        )
    return render(
        request,
        "payapp/admin_users.html",
        {"accounts": accounts, "query": query},
    )


@admin_required
def admin_transactions(request: HttpRequest) -> HttpResponse:
    """Show every transaction and every payment request on the platform."""
    all_transactions = (
        Transaction.objects.select_related("sender", "recipient")
        .order_by("-created_at", "-id")
    )
    all_requests = (
        PaymentRequest.objects.select_related(
            "requester", "target", "settled_transaction"
        )
        .order_by("-created_at", "-id")
    )
    return render(
        request,
        "payapp/admin_transactions.html",
        {"transactions": all_transactions, "payment_requests": all_requests},
    )


@admin_required
def admin_register(request: HttpRequest) -> HttpResponse:
    """
    Register another administrator.

    Uses :class:`register.forms.AdminRegistrationForm`, the only form whose
    ``save()`` creates staff/superuser accounts; ordinary users cannot reach
    this page (403) and therefore cannot promote themselves.
    """
    if request.method == "POST":
        form = AdminRegistrationForm(request.POST)
        if form.is_valid():
            new_admin = form.save()
            messages.success(
                request,
                f"Administrator {new_admin.username} was registered.",
            )
            return redirect("payapp:admin_users")
    else:
        form = AdminRegistrationForm()

    return render(request, "payapp/admin_register.html", {"form": form})
