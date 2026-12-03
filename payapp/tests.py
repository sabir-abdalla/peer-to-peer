"""
Tests for the payment business logic, forms and views.

The tests exercise the service layer directly (balances, ledger rows,
notifications, atomicity) and through the Django test client (status codes,
redirects, access control and the context variables promised by the contract).

Two settings are controlled here:

* ``CONVERSION_SERVICE_URL`` is blanked on every test class, so
  :mod:`restapi.client` uses the hard-coded local rate table instead of making
  a real HTTP request.  This makes the expected amounts exact and keeps the
  suite offline and fast.
* ``TEMPLATES`` points at an in-memory loader with one empty template per page
  name, so these tests do not depend on the UI agent's templates existing.
  They assert on status codes, redirects and database state only.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.messages import get_messages
from django.test import TestCase, override_settings
from django.urls import reverse

from register.models import Account, Currency, User

from .forms import PaymentForm
from .models import Notification, PaymentRequest, Transaction
from .services import PaymentError, execute_payment, respond_to_request

PASSWORD = "Str0ng-Passw0rd!2024"

#: Empty stand-ins for the templates rendered by the payment views.  The UI
#: agent owns the real files; the tests only need the render to succeed.
_STUB_TEMPLATES = {
    name: f"<!doctype html><title>{name}</title>"
    for name in (
        "payapp/dashboard.html",
        "payapp/pay.html",
        "payapp/request_payment.html",
        "payapp/transactions.html",
        "payapp/notifications.html",
        "payapp/request_respond.html",
        "payapp/admin_dashboard.html",
        "payapp/admin_users.html",
        "payapp/admin_transactions.html",
        "payapp/admin_register.html",
        # Error handlers also run with DEBUG=False in tests, so stub the error
        # pages as well; otherwise a deliberate 404 turns into a 500.
        "403.html",
        "403_csrf.html",
        "404.html",
        "500.html",
    )
}

_STUB_TEMPLATE_SETTINGS = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": False,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "payapp.context_processors.notifications",
            ],
            "loaders": [
                ("django.template.loaders.locmem.Loader", _STUB_TEMPLATES),
            ],
        },
    }
]


class PayappFixtureMixin:
    """
    Common fixtures: one GBP user, one USD user, one EUR user and an admin.

    A fresh set of users (and therefore accounts) is created per test class by
    ``setUpTestData``.  The opening balances come from the local rate table:
    1000.00 GBP, 1270.00 USD and 1170.00 EUR.
    """

    @classmethod
    def _make_user(
        cls,
        username: str,
        email: str,
        currency: str = Currency.GBP,
        *,
        first_name: str | None = None,
        last_name: str = "Tester",
        is_staff: bool = False,
    ) -> User:
        """Create a user (and, through the signal, their account)."""
        user = User(
            username=username,
            email=email,
            first_name=first_name or username.title(),
            last_name=last_name,
            is_staff=is_staff,
        )
        user.set_password(PASSWORD)
        # The post_save signal reads this attribute before saving the account.
        user.initial_currency = currency
        user.save()
        return user

    @classmethod
    def setUpTestData(cls) -> None:
        cls.alice = cls._make_user("alice", "alice@example.com", Currency.GBP)
        cls.bob = cls._make_user("bob", "bob@example.com", Currency.GBP)
        cls.carol = cls._make_user("carol", "carol@example.com", Currency.USD)
        cls.dave = cls._make_user("dave", "dave@example.com", Currency.EUR)
        cls.admin = cls._make_user(
            "admin", "admin@example.com", Currency.GBP, is_staff=True
        )

    def _balance(self, user: User) -> Decimal:
        """Return the user's current balance, read fresh from the database."""
        return Account.objects.get(user=user).balance

    def _make_request(
        self,
        requester: User,
        target: User,
        amount: Decimal = Decimal("40.00"),
        note: str = "",
    ) -> PaymentRequest:
        """Create a pending payment request in the requester's currency."""
        return PaymentRequest.objects.create(
            requester=requester,
            target=target,
            amount=amount,
            currency=requester.currency,
            note=note,
        )


@override_settings(CONVERSION_SERVICE_URL="")
class PaymentServiceTests(PayappFixtureMixin, TestCase):
    """Direct payments: balances, conversions, ledger rows and notifications."""

    def test_same_currency_payment_moves_exact_amount(self) -> None:
        """A GBP payment debits and credits the same number of pounds."""
        ledger_entry = execute_payment(
            self.alice, self.bob, Decimal("25.00"), note="Lunch"
        )

        self.assertEqual(self._balance(self.alice), Decimal("975.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1025.00"))
        self.assertEqual(Transaction.objects.count(), 1)
        self.assertEqual(ledger_entry.amount, Decimal("25.00"))
        self.assertEqual(ledger_entry.currency, "GBP")
        self.assertEqual(ledger_entry.converted_amount, Decimal("25.00"))
        self.assertEqual(ledger_entry.converted_currency, "GBP")
        self.assertEqual(ledger_entry.rate, Decimal("1.00000000"))
        self.assertEqual(ledger_entry.note, "Lunch")
        self.assertTrue(ledger_entry.reference)

    def test_payment_creates_notifications_for_both_parties(self) -> None:
        """Both sides receive one clear notification about the payment."""
        execute_payment(self.alice, self.bob, Decimal("25.00"))

        sent_note = Notification.objects.get(user=self.alice)
        received_note = Notification.objects.get(user=self.bob)

        self.assertIn("sent", sent_note.message)
        self.assertIn("£25.00 GBP", sent_note.message)
        self.assertIn("bob@example.com", sent_note.message)
        self.assertEqual(sent_note.level, Notification.Level.SUCCESS)

        self.assertIn("received", received_note.message)
        self.assertIn("£25.00 GBP", received_note.message)
        self.assertIn("alice@example.com", received_note.message)
        self.assertEqual(received_note.level, Notification.Level.SUCCESS)

    def test_cross_currency_payment_credits_converted_amount(self) -> None:
        """GBP 100 to a USD account credits exactly USD 127.00 at rate 1.27."""
        starting_usd = self._balance(self.carol)

        ledger_entry = execute_payment(self.alice, self.carol, Decimal("100.00"))

        self.assertEqual(self._balance(self.alice), Decimal("900.00"))
        self.assertEqual(self._balance(self.carol), starting_usd + Decimal("127.00"))
        self.assertEqual(ledger_entry.amount, Decimal("100.00"))
        self.assertEqual(ledger_entry.currency, "GBP")
        self.assertEqual(ledger_entry.converted_amount, Decimal("127.00"))
        self.assertEqual(ledger_entry.converted_currency, "USD")
        self.assertEqual(ledger_entry.rate, Decimal("1.27000000"))

    def test_insufficient_funds_is_rejected_and_nothing_changes(self) -> None:
        """A promise of more money than the payer holds changes nothing."""
        with self.assertRaises(PaymentError):
            execute_payment(self.alice, self.bob, Decimal("1000.01"))

        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1000.00"))
        self.assertFalse(Transaction.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_payer_and_recipient_cannot_be_the_same_user(self) -> None:
        """A self-payment is refused before any balance is touched."""
        with self.assertRaises(PaymentError):
            execute_payment(self.alice, self.alice, Decimal("10.00"))

        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertFalse(Transaction.objects.exists())

    def test_non_positive_amount_is_rejected(self) -> None:
        """Zero and negative amounts are invalid."""
        for amount in (Decimal("0"), Decimal("-5.00")):
            with self.subTest(amount=amount):
                with self.assertRaises(PaymentError):
                    execute_payment(self.alice, self.bob, amount)

        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1000.00"))
        self.assertFalse(Transaction.objects.exists())

    def test_balances_are_re_read_under_lock(self) -> None:
        """A stale user object cannot spend a balance that has been spent."""
        stale_alice = User.objects.get(pk=self.alice.pk)
        stale_bob = User.objects.get(pk=self.bob.pk)

        # Simulate another committed payment that the stale object never saw.
        Account.objects.filter(user=self.alice).update(balance=Decimal("10.00"))

        with self.assertRaises(PaymentError):
            execute_payment(stale_alice, stale_bob, Decimal("25.00"))

        execute_payment(stale_alice, stale_bob, Decimal("10.00"))
        self.assertEqual(self._balance(self.alice), Decimal("0.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1010.00"))


@override_settings(CONVERSION_SERVICE_URL="")
class PaymentRequestServiceTests(PayappFixtureMixin, TestCase):
    """Paying and rejecting payment requests, including the conversion direction."""

    def test_target_can_pay_same_currency_request(self) -> None:
        """Paying a request moves the requested amount and links the ledger row."""
        request_row = self._make_request(
            self.bob, self.alice, Decimal("40.00"), note="Dinner"
        )

        updated = respond_to_request(request_row, self.alice, "pay")

        self.assertEqual(updated.status, PaymentRequest.Status.PAID)
        self.assertIsNotNone(updated.settled_transaction)
        self.assertEqual(updated.settled_transaction.amount, Decimal("40.00"))
        self.assertEqual(self._balance(self.alice), Decimal("960.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1040.00"))

    def test_pay_cross_currency_request_credits_exact_requested_amount(self) -> None:
        """A USD target pays the GBP equivalent, but the requester gets 100.00 GBP."""
        request_row = self._make_request(self.bob, self.carol, Decimal("100.00"))

        updated = respond_to_request(request_row, self.carol, "pay")

        self.assertEqual(updated.status, PaymentRequest.Status.PAID)
        self.assertEqual(self._balance(self.carol), Decimal("1143.00"))  # 1270 - 127
        self.assertEqual(self._balance(self.bob), Decimal("1100.00"))  # exact request
        transaction = updated.settled_transaction
        self.assertEqual(transaction.sender, self.carol)
        self.assertEqual(transaction.recipient, self.bob)
        self.assertEqual(transaction.amount, Decimal("127.00"))
        self.assertEqual(transaction.currency, "USD")
        self.assertEqual(transaction.converted_amount, Decimal("100.00"))
        self.assertEqual(transaction.converted_currency, "GBP")

    def test_rejecting_a_request_changes_no_balances(self) -> None:
        """Rejection only updates the status and notifies the requester."""
        request_row = self._make_request(self.bob, self.alice, Decimal("40.00"))

        updated = respond_to_request(request_row, self.alice, "reject")

        self.assertEqual(updated.status, PaymentRequest.Status.REJECTED)
        self.assertIsNone(updated.settled_transaction)
        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1000.00"))
        self.assertFalse(Transaction.objects.exists())
        note = Notification.objects.get(user=self.bob)
        self.assertIn("rejected", note.message)
        self.assertEqual(note.level, Notification.Level.WARNING)

    def test_only_the_target_may_respond(self) -> None:
        """Somebody else cannot pay (or reject) a request addressed elsewhere."""
        request_row = self._make_request(self.bob, self.alice, Decimal("40.00"))

        with self.assertRaises(PaymentError):
            respond_to_request(request_row, self.carol, "pay")

        request_row.refresh_from_db()
        self.assertEqual(request_row.status, PaymentRequest.Status.PENDING)
        self.assertEqual(self._balance(self.carol), Decimal("1270.00"))

    def test_request_cannot_be_answered_twice(self) -> None:
        """The locked request row stops a duplicate settlement."""
        request_row = self._make_request(self.bob, self.alice, Decimal("40.00"))
        respond_to_request(request_row, self.alice, "pay")

        with self.assertRaises(PaymentError):
            respond_to_request(request_row, self.alice, "pay")

        self.assertEqual(self._balance(self.bob), Decimal("1040.00"))
        self.assertEqual(Transaction.objects.count(), 1)

    def test_unknown_action_is_rejected(self) -> None:
        """Only ``pay`` and ``reject`` are accepted."""
        request_row = self._make_request(self.bob, self.alice, Decimal("40.00"))

        with self.assertRaises(PaymentError):
            respond_to_request(request_row, self.alice, "maybe")

        request_row.refresh_from_db()
        self.assertEqual(request_row.status, PaymentRequest.Status.PENDING)

    def test_insufficient_funds_leaves_request_pending(self) -> None:
        """The payer's balance guard fires before any request state changes."""
        request_row = self._make_request(
            self.bob, self.alice, Decimal("5000.00")
        )

        with self.assertRaises(PaymentError):
            respond_to_request(request_row, self.alice, "pay")

        request_row.refresh_from_db()
        self.assertEqual(request_row.status, PaymentRequest.Status.PENDING)
        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertFalse(Transaction.objects.exists())


@override_settings(CONVERSION_SERVICE_URL="", TEMPLATES=_STUB_TEMPLATE_SETTINGS)
class UserViewTests(PayappFixtureMixin, TestCase):
    """The user-facing views: rendering, redirects, filtering and notifications."""

    def setUp(self) -> None:
        self.client.force_login(self.alice)

    def test_make_payment_get_renders_form(self) -> None:
        """The pay page renders a bound-to-user form."""
        response = self.client.get(reverse("payapp:pay"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "payapp/pay.html")
        self.assertIsInstance(response.context["form"], PaymentForm)
        self.assertEqual(response.context["account"].user, self.alice)

    def test_make_payment_prefills_amount_from_query_string(self) -> None:
        """``?amount=`` pre-fills the amount field."""
        response = self.client.get(reverse("payapp:pay"), {"amount": "12.50"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial.get("amount"), "12.50")

    def test_make_payment_post_transfers_money(self) -> None:
        """A valid POST moves the money and redirects to the dashboard."""
        response = self.client.post(
            reverse("payapp:pay"),
            {
                "recipient_email": "bob@example.com",
                "amount": "10.00",
                "note": "Coffee",
            },
        )

        self.assertRedirects(response, reverse("payapp:dashboard"))
        self.assertEqual(self._balance(self.alice), Decimal("990.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1010.00"))
        transaction = Transaction.objects.get()
        self.assertEqual(transaction.note, "Coffee")

    def test_make_payment_rejects_insufficient_funds(self) -> None:
        """A form-level balance check keeps the balances untouched."""
        response = self.client.post(
            reverse("payapp:pay"),
            {"recipient_email": "bob@example.com", "amount": "5000.00", "note": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("amount", response.context["form"].errors)
        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertFalse(Transaction.objects.exists())

    def test_make_payment_rejects_unknown_email(self) -> None:
        """An email that is not registered produces a clear field error."""
        response = self.client.post(
            reverse("payapp:pay"),
            {"recipient_email": "nobody@example.com", "amount": "10.00"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("recipient_email", response.context["form"].errors)
        self.assertIn(
            "No account is registered with that email address.",
            response.context["form"].errors["recipient_email"],
        )

    def test_make_payment_rejects_paying_yourself(self) -> None:
        """The payer's own address is not a valid recipient."""
        response = self.client.post(
            reverse("payapp:pay"),
            {"recipient_email": "alice@example.com", "amount": "10.00"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("recipient_email", response.context["form"].errors)
        self.assertIn(
            "You cannot pay yourself.",
            response.context["form"].errors["recipient_email"],
        )

    def test_request_payment_creates_request_and_notifies_target(self) -> None:
        """A request is stored in the requester's currency and notifies the target."""
        response = self.client.post(
            reverse("payapp:request_payment"),
            {
                "target_email": "carol@example.com",
                "amount": "30.00",
                "note": "Trip",
            },
        )

        self.assertRedirects(response, reverse("payapp:dashboard"))
        payment_request = PaymentRequest.objects.get()
        self.assertEqual(payment_request.requester, self.alice)
        self.assertEqual(payment_request.target, self.carol)
        self.assertEqual(payment_request.amount, Decimal("30.00"))
        self.assertEqual(payment_request.currency, "GBP")
        self.assertEqual(payment_request.status, PaymentRequest.Status.PENDING)
        note = Notification.objects.get(user=self.carol)
        self.assertIn("requested", note.message)
        self.assertIn("£30.00 GBP", note.message)

    def test_request_payment_rejects_requesting_from_yourself(self) -> None:
        """The requester cannot target their own account."""
        response = self.client.post(
            reverse("payapp:request_payment"),
            {"target_email": "alice@example.com", "amount": "10.00"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("target_email", response.context["form"].errors)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_request_payment_rejects_unknown_email(self) -> None:
        """An unregistered target address produces the same clear field error."""
        response = self.client.post(
            reverse("payapp:request_payment"),
            {"target_email": "nobody@example.com", "amount": "10.00"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("target_email", response.context["form"].errors)
        self.assertIn(
            "No account is registered with that email address.",
            response.context["form"].errors["target_email"],
        )
        self.assertFalse(PaymentRequest.objects.exists())

    def test_transactions_view_never_contains_other_users_rows(self) -> None:
        """The sent/received/request querysets are scoped to the signed-in user."""
        own_transaction = execute_payment(self.alice, self.bob, Decimal("10.00"))
        other_transaction = execute_payment(self.carol, self.dave, Decimal("20.00"))
        received_request = self._make_request(self.bob, self.alice)
        sent_request = self._make_request(self.alice, self.carol)

        response = self.client.get(reverse("payapp:transactions"))

        self.assertEqual(response.status_code, 200)
        self.assertIn(own_transaction, response.context["sent"])
        self.assertNotIn(other_transaction, response.context["sent"])
        self.assertNotIn(other_transaction, response.context["received"])
        self.assertIn(received_request, response.context["requests_received"])
        self.assertNotIn(sent_request, response.context["requests_received"])
        self.assertIn(sent_request, response.context["requests_sent"])
        self.assertNotIn(received_request, response.context["requests_sent"])

    def test_dashboard_totals_use_the_users_own_currency(self) -> None:
        """Totals sum the user's side of each transaction."""
        execute_payment(self.alice, self.bob, Decimal("50.00"))
        execute_payment(self.bob, self.alice, Decimal("30.00"))

        response = self.client.get(reverse("payapp:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["sent_total"], Decimal("50.00"))
        self.assertEqual(response.context["received_total"], Decimal("30.00"))
        self.assertEqual(self._balance(self.alice), Decimal("980.00"))
        self.assertEqual(len(response.context["recent_transactions"]), 2)

    def test_notifications_view_lists_only_own_notifications(self) -> None:
        """One user's notification list never shows another user's messages."""
        own = Notification.objects.create(user=self.alice, message="Your message")
        other = Notification.objects.create(user=self.bob, message="Their message")

        response = self.client.get(reverse("payapp:notifications"))

        self.assertEqual(response.status_code, 200)
        self.assertIn(own, response.context["notifications"])
        self.assertNotIn(other, response.context["notifications"])

    def test_notification_read_marks_own_notification(self) -> None:
        """POST marks the notification read and redirects to the list."""
        notification = Notification.objects.create(
            user=self.alice, message="Read me"
        )

        response = self.client.post(
            reverse("payapp:notification_read", args=[notification.pk])
        )

        self.assertRedirects(response, reverse("payapp:notifications"))
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

    def test_notification_read_returns_404_for_another_users_notification(
        self,
    ) -> None:
        """Ownership is enforced by the queryset lookup (404, not 403)."""
        notification = Notification.objects.create(
            user=self.bob, message="Private"
        )

        response = self.client.post(
            reverse("payapp:notification_read", args=[notification.pk])
        )

        self.assertEqual(response.status_code, 404)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_notification_read_is_post_only(self) -> None:
        """A GET must not change state."""
        notification = Notification.objects.create(
            user=self.alice, message="Read me"
        )

        response = self.client.get(
            reverse("payapp:notification_read", args=[notification.pk])
        )

        self.assertEqual(response.status_code, 405)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_request_respond_get_renders_for_target(self) -> None:
        """The target sees the request detail page."""
        request_row = self._make_request(self.bob, self.alice)

        response = self.client.get(
            reverse("payapp:request_respond", args=[request_row.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["payment_request"].pk, request_row.pk
        )

    def test_request_respond_returns_404_for_someone_elses_request(self) -> None:
        """A request addressed to another user is indistinguishable from missing."""
        request_row = self._make_request(self.bob, self.alice)

        self.client.force_login(self.carol)
        response = self.client.get(
            reverse("payapp:request_respond", args=[request_row.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_request_respond_pays_on_post(self) -> None:
        """POST action=pay settles the request and redirects to the dashboard."""
        request_row = self._make_request(self.bob, self.alice, Decimal("40.00"))

        response = self.client.post(
            reverse("payapp:request_respond", args=[request_row.pk]),
            {"action": "pay"},
        )

        self.assertRedirects(response, reverse("payapp:dashboard"))
        request_row.refresh_from_db()
        self.assertEqual(request_row.status, PaymentRequest.Status.PAID)
        self.assertIsNotNone(request_row.settled_transaction)
        self.assertEqual(self._balance(self.bob), Decimal("1040.00"))

    def test_request_respond_rejects_on_post(self) -> None:
        """POST action=reject rejects the request and leaves money alone."""
        request_row = self._make_request(self.bob, self.alice, Decimal("40.00"))

        response = self.client.post(
            reverse("payapp:request_respond", args=[request_row.pk]),
            {"action": "reject"},
        )

        self.assertRedirects(response, reverse("payapp:dashboard"))
        request_row.refresh_from_db()
        self.assertEqual(request_row.status, PaymentRequest.Status.REJECTED)
        self.assertEqual(self._balance(self.alice), Decimal("1000.00"))
        self.assertEqual(self._balance(self.bob), Decimal("1000.00"))

    def test_request_respond_shows_error_when_funds_are_insufficient(self) -> None:
        """A PaymentError becomes a flash message, not a crash."""
        request_row = self._make_request(self.bob, self.alice, Decimal("5000.00"))

        response = self.client.post(
            reverse("payapp:request_respond", args=[request_row.pk]),
            {"action": "pay"},
        )

        self.assertEqual(response.status_code, 200)
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any("enough money" in message for message in messages))
        request_row.refresh_from_db()
        self.assertEqual(request_row.status, PaymentRequest.Status.PENDING)
        self.assertFalse(Transaction.objects.exists())


@override_settings(CONVERSION_SERVICE_URL="", TEMPLATES=_STUB_TEMPLATE_SETTINGS)
class AccessControlTests(PayappFixtureMixin, TestCase):
    """Login requirements, administrator-only pages and data-level scoping."""

    def test_anonymous_users_are_redirected_from_user_pages(self) -> None:
        """Every user page requires authentication."""
        for url_name in (
            "payapp:dashboard",
            "payapp:pay",
            "payapp:request_payment",
            "payapp:transactions",
            "payapp:notifications",
        ):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("register:login")))

    def test_anonymous_users_are_redirected_from_admin_pages(self) -> None:
        """Admin pages also require a login before the staff check happens."""
        for url_name in (
            "payapp:admin_dashboard",
            "payapp:admin_users",
            "payapp:admin_transactions",
            "payapp:admin_register",
        ):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("register:login")))

    def test_normal_user_gets_403_on_every_admin_page(self) -> None:
        """Signed-in non-staff users are forbidden, not redirected."""
        self.client.force_login(self.alice)
        for url_name in (
            "payapp:admin_dashboard",
            "payapp:admin_users",
            "payapp:admin_transactions",
            "payapp:admin_register",
        ):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 403)

    def test_administrator_can_open_every_admin_page(self) -> None:
        """Staff users see the admin area."""
        self.client.force_login(self.admin)
        for url_name in (
            "payapp:admin_dashboard",
            "payapp:admin_users",
            "payapp:admin_transactions",
            "payapp:admin_register",
        ):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)


@override_settings(CONVERSION_SERVICE_URL="", TEMPLATES=_STUB_TEMPLATE_SETTINGS)
class AdminViewTests(PayappFixtureMixin, TestCase):
    """The administrator pages: visibility of every account and transaction."""

    def setUp(self) -> None:
        self.client.force_login(self.admin)

    def test_admin_users_lists_every_account(self) -> None:
        """No account is hidden from an administrator."""
        response = self.client.get(reverse("payapp:admin_users"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["accounts"]), User.objects.count())
        listed = {account.user.username for account in response.context["accounts"]}
        self.assertEqual(
            listed,
            {user.username for user in User.objects.all()},
        )

    def test_admin_users_search_filters_by_username_and_email(self) -> None:
        """``?q=`` searches username, email, first name and last name."""
        by_username = self.client.get(reverse("payapp:admin_users"), {"q": "alice"})
        self.assertEqual(len(by_username.context["accounts"]), 1)
        self.assertEqual(
            by_username.context["accounts"][0].user, self.alice
        )
        self.assertEqual(by_username.context["query"], "alice")

        by_email = self.client.get(
            reverse("payapp:admin_users"), {"q": "carol@example.com"}
        )
        self.assertEqual(len(by_email.context["accounts"]), 1)
        self.assertEqual(by_email.context["accounts"][0].user, self.carol)

    def test_admin_transactions_lists_all_transactions_and_requests(self) -> None:
        """Every user's ledger rows and requests are visible to an administrator."""
        execute_payment(self.alice, self.bob, Decimal("10.00"))
        execute_payment(self.carol, self.dave, Decimal("20.00"))
        self._make_request(self.bob, self.alice)

        response = self.client.get(reverse("payapp:admin_transactions"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["transactions"]), 2)
        self.assertEqual(len(response.context["payment_requests"]), 1)

    def test_admin_dashboard_reports_totals_and_counts(self) -> None:
        """The admin dashboard sums balances per currency and counts activity."""
        execute_payment(self.alice, self.bob, Decimal("100.00"))
        self._make_request(self.bob, self.alice)

        response = self.client.get(reverse("payapp:admin_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["transaction_count"], 1)
        self.assertEqual(response.context["pending_request_count"], 1)
        self.assertEqual(
            response.context["administrator_count"],
            User.objects.filter(is_staff=True).count(),
        )
        self.assertEqual(len(response.context["recent_transactions"]), 1)
        totals = response.context["totals"]
        # The data migration seeds admin1 with a GBP 1,000.00 account, hence
        # 4,000 GBP: alice 900 + bob 1,100 + admin 1,000 + admin1 1,000.
        self.assertEqual(totals["GBP"], Decimal("4000.00"))
        self.assertEqual(totals["USD"], Decimal("1270.00"))
        self.assertEqual(totals["EUR"], Decimal("1170.00"))

    def test_admin_register_creates_a_new_administrator(self) -> None:
        """The admin-only form creates a staff, superuser account."""
        response = self.client.post(
            reverse("payapp:admin_register"),
            {
                "username": "admin2",
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace@example.com",
                "currency": Currency.USD,
                "password1": "Adm1n-Passw0rd!2024",
                "password2": "Adm1n-Passw0rd!2024",
            },
        )

        self.assertRedirects(response, reverse("payapp:admin_users"))
        new_admin = User.objects.get(username="admin2")
        self.assertTrue(new_admin.is_staff)
        self.assertTrue(new_admin.is_superuser)
        self.assertEqual(new_admin.email, "grace@example.com")
        self.assertTrue(Account.objects.filter(user=new_admin).exists())
