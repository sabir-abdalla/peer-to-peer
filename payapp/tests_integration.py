"""
End-to-end integration tests: every page, every role, over HTTP.

The unit tests in ``tests.py`` check the business rules.  This module checks the
*joined-up* application the way a marker will experience it: it signs in as an
ordinary user and as an administrator, requests every route, and asserts that
the page renders, that the data on it belongs to the right person, and that the
access-control and security headers actually arrive at the browser.

It is intentionally independent of the other test modules: it builds its own
dataset through the real services so that a regression in any layer - model,
service, view, template or URLConf - fails here.
"""

from __future__ import annotations

from decimal import Decimal

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from payapp.models import PaymentRequest, Transaction
from payapp.services import execute_payment
from register.models import Account, User

PASSWORD = "IntegrationPass123"


def make_user(username: str, email: str, currency: str = "GBP", **extra) -> User:
    """
    Create a user with a chosen account currency.

    The ``initial_currency`` attribute is read by the ``post_save`` signal that
    opens the account, so it has to be set before the row is saved.
    """
    user = User(username=username, email=email, **extra)
    user.initial_currency = currency
    user.set_password(PASSWORD)
    user.save()
    return user


@override_settings(CONVERSION_SERVICE_URL="")
class PageRenderingTests(TestCase):
    """Render every page as the role that is allowed to see it."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create two ordinary users (different currencies) and an administrator."""
        cls.alice = make_user(
            "alice_it",
            "alice.it@example.com",
            "GBP",
            first_name="Alice",
            last_name="Integration",
        )
        cls.bob = make_user(
            "bob_it", "bob.it@example.com", "USD", first_name="Bob", last_name="Integration"
        )
        cls.admin = make_user(
            "admin_it",
            "admin.it@example.com",
            "GBP",
            first_name="Ada",
            last_name="Admin",
            is_staff=True,
            is_superuser=True,
        )
        cls.transaction = execute_payment(
            cls.alice, cls.bob, Decimal("25.00"), "Integration payment"
        )
        cls.payment_request = PaymentRequest.objects.create(
            requester=cls.bob,
            target=cls.alice,
            amount=Decimal("10.00"),
            currency="USD",
            note="Integration request",
        )

    def test_user_pages_render_for_a_signed_in_user(self) -> None:
        """Every ordinary page returns 200 for its owner."""
        self.client.force_login(self.alice)
        for name in (
            "payapp:dashboard",
            "payapp:pay",
            "payapp:request_payment",
            "payapp:transactions",
            "payapp:notifications",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_payment_request_detail_renders_for_its_target(self) -> None:
        """The person asked can open the request and sees its amount."""
        self.client.force_login(self.alice)
        response = self.client.get(
            reverse("payapp:request_respond", args=[self.payment_request.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Integration request")

    def test_administrator_pages_render_for_staff(self) -> None:
        """Every administrator page returns 200 for an administrator."""
        self.client.force_login(self.admin)
        for name in (
            "payapp:admin_dashboard",
            "payapp:admin_users",
            "payapp:admin_transactions",
            "payapp:admin_register",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_administrator_sees_every_account_and_transaction(self) -> None:
        """The administrator pages list data owned by other users."""
        self.client.force_login(self.admin)
        users_page = self.client.get(reverse("payapp:admin_users"))
        ledger_page = self.client.get(reverse("payapp:admin_transactions"))
        self.assertContains(users_page, "alice.it@example.com")
        self.assertContains(users_page, "bob.it@example.com")
        self.assertContains(ledger_page, self.transaction.reference)

    def test_transaction_page_never_shows_another_users_payment(self) -> None:
        """A user's own history contains only that user's rows."""
        outsider = make_user("outsider_it", "outsider.it@example.com")
        self.client.force_login(outsider)
        response = self.client.get(reverse("payapp:transactions"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.transaction.reference)

    def test_anonymous_visitors_are_redirected_to_the_login_page(self) -> None:
        """Every protected page requires a session."""
        for name in (
            "payapp:dashboard",
            "payapp:pay",
            "payapp:request_payment",
            "payapp:transactions",
            "payapp:notifications",
            "payapp:admin_dashboard",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("register:login"), response["Location"])

    def test_no_template_syntax_leaks_into_the_rendered_pages(self) -> None:
        """
        Template comments and tags must never reach the browser as text.

        Django's ``{# ... #}`` comment only works on a single line: a multi-line
        one is not parsed and is rendered verbatim, so this test would have
        caught a leaking comment in the navigation menu.
        """
        self.client.force_login(self.alice)
        for name in (
            "payapp:dashboard",
            "payapp:pay",
            "payapp:request_payment",
            "payapp:transactions",
            "payapp:notifications",
            "register:login",
            "register:register",
        ):
            with self.subTest(page=name):
                body = self.client.get(reverse(name)).content.decode()
                for marker in ("{#", "#}", "{%"):
                    self.assertNotIn(marker, body, f"{marker} leaked into {name}")

    def test_ordinary_user_is_forbidden_from_every_administrator_page(self) -> None:
        """A signed-in non-staff user receives 403, and no administrator data."""
        self.client.force_login(self.alice)
        for name in (
            "payapp:admin_dashboard",
            "payapp:admin_users",
            "payapp:admin_transactions",
            "payapp:admin_register",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)
                self.assertNotContains(
                    response, "admin.it@example.com", status_code=403
                )


@override_settings(CONVERSION_SERVICE_URL="")
class SecurityIntegrationTests(TestCase):
    """Check the security properties the brief asks for, from the outside."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create one user who owns a payment carrying an XSS payload."""
        cls.user = make_user(
            "sec_it",
            "sec.it@example.com",
            first_name="<script>alert('xss')</script>",
            last_name="Payload",
        )
        cls.other = make_user("sec_other", "sec.other@example.com")
        cls.transaction = execute_payment(
            cls.user,
            cls.other,
            Decimal("5.00"),
            "<script>alert('note')</script>",
        )

    def test_security_headers_are_sent_with_html_pages(self) -> None:
        """CSP, clickjacking, sniffing and referrer protections reach the browser."""
        self.client.force_login(self.user)
        response = self.client.get(reverse("payapp:dashboard"))

        policy = response["Content-Security-Policy"]
        self.assertIn("default-src 'self'", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertIn("script-src 'self'", policy)
        self.assertNotIn("unsafe-eval", policy)
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertIn("Permissions-Policy", response)

    def test_user_supplied_html_is_escaped_on_every_page_that_shows_it(self) -> None:
        """Names and notes are escaped, so stored XSS cannot execute."""
        self.client.force_login(self.user)
        for name in ("payapp:transactions", "payapp:notifications", "payapp:dashboard"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "<script>alert('note')</script>")
                self.assertContains(response, "&lt;script&gt;")

    def test_post_without_a_csrf_token_is_rejected(self) -> None:
        """CSRF protection refuses a forged payment."""
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            reverse("payapp:pay"),
            {"recipient_email": self.other.email, "amount": "1.00"},
        )
        self.assertEqual(response.status_code, 403)

    def test_logout_cannot_be_triggered_with_a_get_request(self) -> None:
        """Logout is POST-only, so a link on another site cannot sign a user out."""
        self.client.force_login(self.user)
        response = self.client.get(reverse("register:logout"))
        self.assertEqual(response.status_code, 405)

    def test_sql_injection_attempt_in_the_administrator_search_finds_nothing(self) -> None:
        """The ORM parameterises the search, so the payload is treated as text."""
        admin = make_user(
            "sec_admin", "sec.admin@example.com", is_staff=True, is_superuser=True
        )
        self.client.force_login(admin)
        response = self.client.get(
            reverse("payapp:admin_users"),
            {"q": "' OR 1=1; DROP TABLE register_user; --"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "sec.it@example.com")
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_account_balances_are_exact_decimals(self) -> None:
        """Money never drifts through binary floating point."""
        account = Account.objects.get(user=self.user)
        expected = Decimal("1000.00") - Decimal("5.00")
        self.assertEqual(account.balance, expected)
        self.assertIsInstance(account.balance, Decimal)

    def test_the_rest_conversion_resource_answers_get_only(self) -> None:
        """The REST resource is reachable from the application and GET-only."""
        response = self.client.get("/webapps2026/conversion/GBP/EUR/100/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["converted_amount"], "117.00")
        self.assertEqual(
            self.client.post("/webapps2026/conversion/GBP/EUR/100/").status_code,
            405,
        )


@override_settings(CONVERSION_SERVICE_URL="")
class LedgerConsistencyTests(TestCase):
    """The ledger must always agree with the balances it produced."""

    def test_balances_equal_opening_balance_plus_or_minus_the_ledger(self) -> None:
        """Summing the ledger reproduces every account balance."""
        alice = make_user("ledger_alice", "ledger.alice@example.com")
        bob = make_user("ledger_bob", "ledger.bob@example.com", "EUR")
        execute_payment(alice, bob, Decimal("100.00"))
        execute_payment(bob, alice, Decimal("25.00"))

        # Alice pays GBP 100 (credited to Bob as EUR 117.00), then Bob sends
        # EUR 25.00, which reaches Alice as GBP 21.37 (25 / 1.17, rounded).
        alice_expected = Decimal("1000.00") - Decimal("100.00") + Decimal("21.37")
        bob_expected = Decimal("1170.00") + Decimal("117.00") - Decimal("25.00")

        self.assertEqual(Account.objects.get(user=alice).balance, alice_expected)
        self.assertEqual(Account.objects.get(user=bob).balance, bob_expected)
        self.assertEqual(Transaction.objects.count(), 2)
