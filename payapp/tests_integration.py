from __future__ import annotations

from decimal import Decimal

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from payapp.models import PaymentRequest, Transaction
from payapp.services import execute_payment
from register.models import Account, User

PASSWORD = "IntegrationPass123"


def make_user(username: str, email: str, currency: str = "GBP", **extra) -> User:
    user = User(username=username, email=email, **extra)
    user.initial_currency = currency
    user.set_password(PASSWORD)
    user.save()
    return user


@override_settings(CONVERSION_SERVICE_URL="")
class PageRenderingTests(TestCase):

    @classmethod
    def setUpTestData(cls) -> None:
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
        self.client.force_login(self.alice)
        response = self.client.get(
            reverse("payapp:request_respond", args=[self.payment_request.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Integration request")

    def test_administrator_pages_render_for_staff(self) -> None:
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
        self.client.force_login(self.admin)
        users_page = self.client.get(reverse("payapp:admin_users"))
        ledger_page = self.client.get(reverse("payapp:admin_transactions"))
        self.assertContains(users_page, "alice.it@example.com")
        self.assertContains(users_page, "bob.it@example.com")
        self.assertContains(ledger_page, self.transaction.reference)

    def test_transaction_page_never_shows_another_users_payment(self) -> None:
        outsider = make_user("outsider_it", "outsider.it@example.com")
        self.client.force_login(outsider)
        response = self.client.get(reverse("payapp:transactions"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.transaction.reference)

    def test_anonymous_visitors_are_redirected_to_the_login_page(self) -> None:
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
        self.client.force_login(self.user)
        for name in ("payapp:transactions", "payapp:notifications", "payapp:dashboard"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "<script>alert('note')</script>")
                self.assertContains(response, "&lt;script&gt;")

    def test_post_without_a_csrf_token_is_rejected(self) -> None:
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(
            reverse("payapp:pay"),
            {"recipient_email": self.other.email, "amount": "1.00"},
        )
        self.assertEqual(response.status_code, 403)

    def test_logout_cannot_be_triggered_with_a_get_request(self) -> None:
        self.client.force_login(self.user)
        response = self.client.get(reverse("register:logout"))
        self.assertEqual(response.status_code, 405)

    def test_sql_injection_attempt_in_the_administrator_search_finds_nothing(self) -> None:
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
        account = Account.objects.get(user=self.user)
        expected = Decimal("1000.00") - Decimal("5.00")
        self.assertEqual(account.balance, expected)
        self.assertIsInstance(account.balance, Decimal)

    def test_the_rest_conversion_resource_answers_get_only(self) -> None:
        response = self.client.get("/webapps2026/conversion/GBP/EUR/100/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["converted_amount"], "117.00")
        self.assertEqual(
            self.client.post("/webapps2026/conversion/GBP/EUR/100/").status_code,
            405,
        )


@override_settings(CONVERSION_SERVICE_URL="")
class LedgerConsistencyTests(TestCase):

    def test_balances_equal_opening_balance_plus_or_minus_the_ledger(self) -> None:
        alice = make_user("ledger_alice", "ledger.alice@example.com")
        bob = make_user("ledger_bob", "ledger.bob@example.com", "EUR")
        execute_payment(alice, bob, Decimal("100.00"))
        execute_payment(bob, alice, Decimal("25.00"))

        alice_expected = Decimal("1000.00") - Decimal("100.00") + Decimal("21.37")
        bob_expected = Decimal("1170.00") + Decimal("117.00") - Decimal("25.00")

        self.assertEqual(Account.objects.get(user=alice).balance, alice_expected)
        self.assertEqual(Account.objects.get(user=bob).balance, bob_expected)
        self.assertEqual(Transaction.objects.count(), 2)
