"""
Test suite for registration, authentication and account provisioning.

Two deliberate isolation decisions make these tests runnable while the other
developers are still working on their files:

``CONVERSION_SERVICE_URL=""``
    Every ``TestCase`` that creates a user is decorated with this override.
    Opening balances are computed by the ``post_save`` signal, which would
    otherwise issue a real HTTP request to the conversion service and make the
    suite slow and network dependent.  With an empty base URL
    :mod:`restapi.client` falls back to :mod:`restapi.rates`, whose fixed table
    produces exactly ``1270.00`` USD and ``1170.00`` EUR for the ``1000.00`` GBP
    baseline.

``TemplateFallbackMixin``
    A minimal, per-test template directory, searched before the project's
    ``templates/`` directory, so that page-rendering assertions never depend on
    the presentation layer being finished.  The template *name* is still
    asserted, which is the part of the contract this application owns.

The ``urlpatterns`` at the bottom of this module are a test-only URLconf used by
:class:`AdminRequiredTests`; they include the real project routes so that
login redirects and the ``next`` parameter behave exactly as in production.
"""

from __future__ import annotations

import copy
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.messages import get_messages
from django.http import HttpRequest, HttpResponse
from django.test import TestCase, override_settings
from django.urls import include, path, reverse

from register.decorators import admin_required
from register.forms import AdminRegistrationForm, RegistrationForm
from register.models import Account, Currency, User

#: Password used by every test user; it satisfies both configured validators
#: (at least eight characters and not entirely numeric).
PASSWORD = "Str0ngPassw0rd!2024"


def registration_payload(**overrides: object) -> dict[str, object]:
    """Return a valid registration payload, with optional field overrides."""
    payload: dict[str, object] = {
        "username": "alice",
        "first_name": "Alice",
        "last_name": "Example",
        "email": "alice@example.com",
        "currency": "GBP",
        "password1": PASSWORD,
        "password2": PASSWORD,
    }
    payload.update(overrides)
    return payload


class TemplateFallbackMixin:
    """
    Provide minimal templates so view tests do not need the UI agent's files.

    The fallback directory is searched *before* the project's ``templates/``
    directory.  That keeps this suite deterministic even while another agent is
    still writing the real pages, and it keeps a broken template from being
    reported as a failure of the authentication layer.
    """

    #: Minimal, dependency-free pages for the two templates this app renders.
    FALLBACK_TEMPLATES: dict[str, str] = {
        "base.html": (
            '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8">'
            "<title>{% block title %}webapps2024{% endblock %}</title></head>\n"
            '<body>{% for message in messages %}<p class="message">{{ message }}</p>'
            "{% endfor %}{% block content %}{% endblock %}</body>\n</html>\n"
        ),
        "register/register.html": (
            '{% extends "base.html" %}\n{% block content %}\n<h1>Register</h1>\n'
            '<form method="post">{% csrf_token %}{{ form.as_p }}'
            '<button type="submit">Register</button></form>\n{% endblock %}\n'
        ),
        "register/login.html": (
            '{% extends "base.html" %}\n{% block content %}\n<h1>Log in</h1>\n'
            '<form method="post">{% csrf_token %}{{ form.as_p }}'
            '<button type="submit">Log in</button></form>\n{% endblock %}\n'
        ),
    }

    @classmethod
    def setUpClass(cls) -> None:
        """Create the fallback templates and make them the first search path."""
        super().setUpClass()
        template_dir = Path(tempfile.mkdtemp(prefix="webapps2024-test-templates-"))
        for name, body in cls.FALLBACK_TEMPLATES.items():
            target = template_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")

        config = copy.deepcopy(settings.TEMPLATES[0])
        config["DIRS"] = [template_dir, *config["DIRS"]]
        templates_override = override_settings(TEMPLATES=[config])
        templates_override.enable()

        cls.addClassCleanup(templates_override.disable)
        cls.addClassCleanup(shutil.rmtree, template_dir, ignore_errors=True)


@override_settings(CONVERSION_SERVICE_URL="")
class RegistrationFormTests(TestCase):
    """Validation rules and ``save()`` behaviour of the public sign-up form."""

    def test_fields_are_in_the_required_order(self) -> None:
        """The specification fixes the order shown to the applicant."""
        self.assertEqual(
            list(RegistrationForm().fields),
            [
                "username",
                "first_name",
                "last_name",
                "email",
                "currency",
                "password1",
                "password2",
            ],
        )

    def test_currency_defaults_to_gbp(self) -> None:
        """A visitor who does not choose receives a GB Pound account."""
        self.assertEqual(RegistrationForm().fields["currency"].initial, "GBP")

    def test_currency_offers_the_three_supported_currencies(self) -> None:
        """Only the currencies understood by the REST service may be selected."""
        choices = [
            value for value, _label in RegistrationForm().fields["currency"].choices
        ]
        self.assertEqual(choices, ["GBP", "USD", "EUR"])

    def test_currency_help_text_explains_the_baseline(self) -> None:
        """The help text must warn that the GBP baseline is converted."""
        help_text = str(RegistrationForm().fields["currency"].help_text)
        self.assertIn("£1,000.00", help_text)
        self.assertIn("converted", help_text.lower())

    def test_save_uses_the_selected_currency_for_the_account(self) -> None:
        """``save()`` must set ``initial_currency`` before the signal runs."""
        form = RegistrationForm(registration_payload(currency="USD"))
        self.assertTrue(form.is_valid(), form.errors)

        user = form.save()
        account = Account.objects.get(user=user)

        self.assertEqual(account.currency, Currency.USD)
        self.assertEqual(account.balance, Decimal("1270.00"))
        self.assertEqual(user.initial_currency, Currency.USD)

    def test_duplicate_email_is_rejected_ignoring_letter_case(self) -> None:
        """The e-mail address identifies a payer, so it must be unique."""
        User.objects.create_user(
            username="existing",
            email="alice@example.com",
            password=PASSWORD,
        )
        form = RegistrationForm(registration_payload(email="Alice@Example.COM"))

        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)
        self.assertIn("already exists", form.errors["email"][0])

    def test_duplicate_username_is_rejected(self) -> None:
        """Usernames remain the login identifier and must be unique."""
        User.objects.create_user(
            username="alice",
            email="someone-else@example.com",
            password=PASSWORD,
        )
        form = RegistrationForm(registration_payload())

        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)

    def test_password_mismatch_is_rejected(self) -> None:
        """The confirmation field must match the password field."""
        form = RegistrationForm(
            registration_payload(password2="DifferentPassw0rd!2024")
        )

        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_short_password_is_rejected(self) -> None:
        """The configured MinimumLengthValidator must be applied."""
        form = RegistrationForm(
            registration_payload(password1="short", password2="short")
        )

        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_password_of_digits_only_is_rejected(self) -> None:
        """The configured NumericPasswordValidator must be applied."""
        form = RegistrationForm(
            registration_payload(password1="12345678", password2="12345678")
        )

        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_first_name_is_required(self) -> None:
        """Registration must capture the applicant's first name."""
        payload = registration_payload()
        payload.pop("first_name")

        form = RegistrationForm(payload)

        self.assertFalse(form.is_valid())
        self.assertIn("first_name", form.errors)

    def test_last_name_is_required(self) -> None:
        """Registration must capture the applicant's last name."""
        payload = registration_payload()
        payload.pop("last_name")

        form = RegistrationForm(payload)

        self.assertFalse(form.is_valid())
        self.assertIn("last_name", form.errors)


@override_settings(CONVERSION_SERVICE_URL="")
class RegistrationViewTests(TemplateFallbackMixin, TestCase):
    """End-to-end behaviour of the public registration view."""

    def _register(self, **overrides: object) -> HttpResponse:
        """Post a registration payload to the public view and return the reply."""
        return self.client.post(
            reverse("register:register"), registration_payload(**overrides)
        )

    def test_get_renders_the_registration_page(self) -> None:
        """A signed-out visitor can reach the public sign-up page."""
        response = self.client.get(reverse("register:register"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "register/register.html")
        self.assertIsInstance(response.context["form"], RegistrationForm)

    def test_registration_creates_a_gbp_account_with_the_baseline(self) -> None:
        """The GBP account opens at exactly one thousand pounds."""
        self._register(currency="GBP")

        user = User.objects.get(username="alice")
        self.assertEqual(user.first_name, "Alice")
        self.assertEqual(user.last_name, "Example")
        self.assertEqual(user.account.currency, Currency.GBP)
        self.assertEqual(user.account.balance, Decimal("1000.00"))

    def test_registration_converts_the_baseline_for_us_dollars(self) -> None:
        """A USD account receives the converted baseline (1000 * 1.27)."""
        self._register(currency="USD")

        account = Account.objects.get(user__username="alice")
        self.assertEqual(account.currency, Currency.USD)
        self.assertEqual(account.balance, Decimal("1270.00"))

    def test_registration_converts_the_baseline_for_euros(self) -> None:
        """A EUR account receives the converted baseline (1000 * 1.17)."""
        self._register(currency="EUR")

        account = Account.objects.get(user__username="alice")
        self.assertEqual(account.currency, Currency.EUR)
        self.assertEqual(account.balance, Decimal("1170.00"))

    def test_registration_logs_the_user_in_and_redirects(self) -> None:
        """A successful registration ends on the dashboard, already signed in."""
        response = self._register()
        user = User.objects.get(username="alice")

        self.assertRedirects(
            response,
            reverse("payapp:dashboard"),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk))

    def test_success_message_names_the_opening_balance(self) -> None:
        """The flash message quotes the balance in the account's own currency."""
        response = self._register(currency="USD")

        notes = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any("$1,270.00 USD" in note for note in notes),
            f"Opening balance missing from messages: {notes}",
        )

    def test_invalid_registration_re_renders_the_form(self) -> None:
        """A rejected submission keeps the applicant on the form."""
        response = self.client.post(
            reverse("register:register"),
            registration_payload(password2="MismatchedPassw0rd!"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "register/register.html")
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(User.objects.filter(username="alice").exists())

    def test_duplicate_email_does_not_create_a_second_user(self) -> None:
        """A view-level duplicate submission is rejected, not silently merged."""
        User.objects.create_user(
            username="existing",
            email="alice@example.com",
            password=PASSWORD,
        )

        response = self._register()

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(User.objects.filter(username="alice").count(), 0)

    def test_authenticated_visitor_is_redirected_to_the_dashboard(self) -> None:
        """Signed-in users are not shown the registration form again."""
        user = User.objects.create_user(
            username="carol",
            email="carol@example.com",
            password=PASSWORD,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("register:register"))

        self.assertRedirects(
            response,
            reverse("payapp:dashboard"),
            fetch_redirect_response=False,
        )


@override_settings(CONVERSION_SERVICE_URL="")
class LoginLogoutTests(TemplateFallbackMixin, TestCase):
    """Login, login redirects and the POST-only logout."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create the single user used by every test in this class."""
        cls.user = User.objects.create_user(
            username="carol",
            email="carol@example.com",
            password=PASSWORD,
        )

    def test_login_page_is_reachable_while_logged_out(self) -> None:
        """The login form is public and renders the expected template."""
        response = self.client.get(reverse("register:login"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "register/login.html")
        self.assertIsInstance(response.context["form"], AuthenticationForm)

    def test_login_with_valid_credentials_starts_a_session(self) -> None:
        """Correct credentials sign the user in and reach the dashboard."""
        response = self.client.post(
            reverse("register:login"),
            {"username": "carol", "password": PASSWORD},
        )

        self.assertRedirects(
            response,
            reverse("payapp:dashboard"),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.session.get("_auth_user_id"), str(self.user.pk))

    def test_login_with_wrong_password_stays_anonymous(self) -> None:
        """A bad password is rejected without revealing which part was wrong."""
        response = self.client.post(
            reverse("register:login"),
            {"username": "carol", "password": "WrongPassw0rd!2024"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_honours_a_safe_next_parameter(self) -> None:
        """A relative ``next`` target is followed after a successful login."""
        response = self.client.post(
            reverse("register:login") + "?next=/webapps2026/pay/",
            {"username": "carol", "password": PASSWORD},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/webapps2026/pay/")

    def test_login_ignores_an_external_next_parameter(self) -> None:
        """``next`` cannot turn the login page into an open redirect."""
        response = self.client.post(
            reverse("register:login") + "?next=https://evil.example/steal",
            {"username": "carol", "password": PASSWORD},
        )

        self.assertRedirects(
            response,
            reverse("payapp:dashboard"),
            fetch_redirect_response=False,
        )

    def test_authenticated_visitor_is_redirected_away_from_login(self) -> None:
        """``redirect_authenticated_user`` keeps signed-in users out of the form."""
        self.client.force_login(self.user)

        response = self.client.get(reverse("register:login"))

        self.assertRedirects(
            response,
            reverse("payapp:dashboard"),
            fetch_redirect_response=False,
        )

    def test_logout_rejects_get_requests(self) -> None:
        """Django 5 allows POST only, so a GET link cannot end the session."""
        self.client.force_login(self.user)

        response = self.client.get(reverse("register:logout"))

        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def test_logout_with_post_ends_the_session(self) -> None:
        """A POST logout clears the session and returns to the login page."""
        self.client.force_login(self.user)

        response = self.client.post(reverse("register:logout"))

        self.assertRedirects(
            response,
            reverse("register:login"),
            fetch_redirect_response=False,
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_leaves_a_confirmation_message(self) -> None:
        """The login page explains why the user arrived there."""
        self.client.force_login(self.user)

        response = self.client.post(reverse("register:logout"))

        notes = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(
            any("signed out" in note.lower() for note in notes),
            f"Confirmation message missing after logout: {notes}",
        )


@override_settings(CONVERSION_SERVICE_URL="", ROOT_URLCONF="register.tests")
class AdminRequiredTests(TestCase):
    """The ``admin_required`` decorator protects the administrator area."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create one ordinary member and one administrator."""
        cls.member = User.objects.create_user(
            username="dave",
            email="dave@example.com",
            password=PASSWORD,
        )
        cls.administrator = User.objects.create_user(
            username="root",
            email="root@example.com",
            password=PASSWORD,
            is_staff=True,
        )

    def test_anonymous_visitor_is_redirected_to_login(self) -> None:
        """The decorator delegates anonymous users to ``login_required``."""
        response = self.client.get(reverse("test-admin-probe"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("register:login")))
        self.assertIn("next=", response.url)

    def test_ordinary_user_gets_forbidden(self) -> None:
        """A signed-in non-staff user must not see the administrator area."""
        self.client.force_login(self.member)

        with self.assertLogs("django.request", level="WARNING") as captured:
            response = self.client.get(reverse("test-admin-probe"))

        self.assertEqual(response.status_code, 403)
        self.assertIn("Forbidden", captured.output[0])

    def test_administrator_is_allowed(self) -> None:
        """Staff users pass the decorator and reach the view."""
        self.client.force_login(self.administrator)

        response = self.client.get(reverse("test-admin-probe"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "administrator area")

    def test_ordinary_user_cannot_register_an_administrator(self) -> None:
        """The same form is harmless behind the decorator for a normal user."""
        self.client.force_login(self.member)

        with self.assertLogs("django.request", level="WARNING"):
            response = self.client.post(
                reverse("test-admin-register-probe"),
                registration_payload(
                    username="intruder",
                    email="intruder@example.com",
                ),
            )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="intruder").exists())

    def test_administrator_can_register_another_administrator(self) -> None:
        """An administrator submits the form successfully through the view."""
        self.client.force_login(self.administrator)

        response = self.client.post(
            reverse("test-admin-register-probe"),
            registration_payload(
                username="newadmin",
                email="newadmin@example.com",
                currency="GBP",
            ),
        )

        self.assertEqual(response.status_code, 200)
        new_administrator = User.objects.get(username="newadmin")
        self.assertTrue(new_administrator.is_staff)
        self.assertTrue(new_administrator.is_superuser)
        self.assertTrue(Account.objects.filter(user=new_administrator).exists())

    def test_real_admin_page_refuses_an_ordinary_user(self) -> None:
        """The project's own ``payapp:admin_register`` page is not reachable."""
        self.client.force_login(self.member)

        with self.assertLogs("django.request", level="WARNING"):
            response = self.client.post(
                reverse("payapp:admin_register"),
                registration_payload(
                    username="intruder",
                    email="intruder2@example.com",
                ),
            )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="intruder").exists())

    def test_real_admin_page_creates_an_administrator(self) -> None:
        """The administrator page saves the form and returns to the user list."""
        self.client.force_login(self.administrator)

        response = self.client.post(
            reverse("payapp:admin_register"),
            registration_payload(
                username="admin3",
                email="admin3@example.com",
            ),
        )

        self.assertRedirects(
            response,
            reverse("payapp:admin_users"),
            fetch_redirect_response=False,
        )
        new_administrator = User.objects.get(username="admin3")
        self.assertTrue(new_administrator.is_staff)
        self.assertTrue(new_administrator.is_superuser)
        self.assertEqual(Account.objects.filter(user=new_administrator).count(), 1)


@override_settings(CONVERSION_SERVICE_URL="")
class AdminRegistrationFormTests(TestCase):
    """The form administrators use to create further administrators."""

    def test_creates_a_staff_superuser_with_an_account(self) -> None:
        """The new administrator receives staff rights and the chosen account."""
        form = AdminRegistrationForm(
            registration_payload(
                username="admin2",
                email="admin2@example.com",
                currency="EUR",
            )
        )
        self.assertTrue(form.is_valid(), form.errors)

        user = form.save()

        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        account = Account.objects.get(user=user)
        self.assertEqual(account.currency, Currency.EUR)
        self.assertEqual(account.balance, Decimal("1170.00"))

    def test_creates_a_second_administrator(self) -> None:
        """The project ships with ``admin1``; this form adds administrators."""
        before = User.objects.filter(is_staff=True).count()

        form = AdminRegistrationForm(
            registration_payload(
                username="admin2",
                email="admin2@example.com",
            )
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        self.assertEqual(User.objects.filter(is_staff=True).count(), before + 1)

    def test_rejects_a_duplicate_email_address(self) -> None:
        """Administrator accounts obey the same uniqueness rule as users."""
        User.objects.create_user(
            username="existing",
            email="taken@example.com",
            password=PASSWORD,
        )
        form = AdminRegistrationForm(
            registration_payload(
                username="admin2",
                email="TAKEN@example.com",
            )
        )

        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_shares_the_public_form_field_order(self) -> None:
        """Both forms present exactly the same fields in the same order."""
        self.assertEqual(
            list(AdminRegistrationForm().fields),
            list(RegistrationForm().fields),
        )

    def test_first_and_last_name_are_required(self) -> None:
        """Administrators are real people too: both names are mandatory."""
        payload = registration_payload(
            username="admin2",
            email="admin2@example.com",
        )
        payload.pop("last_name")

        form = AdminRegistrationForm(payload)

        self.assertFalse(form.is_valid())
        self.assertIn("last_name", form.errors)


@override_settings(CONVERSION_SERVICE_URL="")
class AccountProvisioningTests(TestCase):
    """Every user owns exactly one account, created by ``register.signals``."""

    def test_new_user_gets_a_gbp_account_with_the_baseline(self) -> None:
        """Creating a user outside the registration form also opens an account."""
        user = User.objects.create_user(
            username="erin",
            email="erin@example.com",
            password=PASSWORD,
        )

        account = Account.objects.get(user=user)

        self.assertEqual(account.currency, Currency.GBP)
        self.assertEqual(account.balance, Decimal("1000.00"))

    def test_signal_uses_the_requested_initial_currency(self) -> None:
        """``initial_currency`` is the hook the two registration forms rely on."""
        user = User(
            username="frank",
            email="frank@example.com",
            first_name="Frank",
            last_name="Example",
        )
        user.set_password(PASSWORD)
        user.initial_currency = "USD"
        user.save()

        account = Account.objects.get(user=user)

        self.assertEqual(account.currency, Currency.USD)
        self.assertEqual(account.balance, Decimal("1270.00"))

    def test_no_user_exists_without_an_account(self) -> None:
        """The signal runs for users created through the ORM, not only forms."""
        User.objects.create_user(
            username="gina",
            email="gina@example.com",
            password=PASSWORD,
        )
        User.objects.create_user(
            username="harry",
            email="harry@example.com",
            password=PASSWORD,
        )

        self.assertEqual(Account.objects.count(), User.objects.count())
        self.assertFalse(User.objects.filter(account__isnull=True).exists())

    def test_saving_the_same_user_twice_does_not_duplicate_the_account(self) -> None:
        """The signal only acts when the user row is first created."""
        user = User.objects.create_user(
            username="ivan",
            email="ivan@example.com",
            password=PASSWORD,
        )

        user.first_name = "Changed"
        user.save()

        self.assertEqual(Account.objects.filter(user=user).count(), 1)


# ---------------------------------------------------------------------------
# Test-only URLConf
# ---------------------------------------------------------------------------
# ``AdminRequiredTests`` needs real HTTP status codes, which requires routing the
# decorated views.  The real project routes are included unchanged, so login
# redirects and the ``next`` parameter behave exactly as in production.


def _administrator_probe(request: HttpRequest) -> HttpResponse:
    """Return a marker response so ``admin_required`` can be observed."""
    return HttpResponse("administrator area")


def _admin_register_probe(request: HttpRequest) -> HttpResponse:
    """Create an administrator through the real form, behind ``admin_required``."""
    form = AdminRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return HttpResponse("administrator created")
    return HttpResponse("administrator form")


urlpatterns = [
    path("", include("webapps2024.urls")),
    path(
        "__test__/admin/",
        admin_required(_administrator_probe),
        name="test-admin-probe",
    ),
    path(
        "__test__/admin/register/",
        admin_required(_admin_register_probe),
        name="test-admin-register-probe",
    ),
]
