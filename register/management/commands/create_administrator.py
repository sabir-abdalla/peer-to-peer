"""
Deployment helper: create an administrator from environment variables.

The specification's ``admin1/admin1`` account is the only administrator a fresh
installation has, and its password is public knowledge.  On a real deployment
the operator creates their own administrator through the application
(Administrator area -> Register an administrator); this command exists so that
the *first* administrator can be created by the platform itself, before anybody
has signed in, and so that ``admin1`` can then be disabled safely.

Usage::

    python manage.py create_administrator ada ada@example.com --password '...'

The password defaults to ``ADMIN_PASSWORD``; ``start.sh`` calls this only when
``SECOND_ADMIN_USERNAME`` and ``SECOND_ADMIN_EMAIL`` are set.
"""

from __future__ import annotations

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from register.models import Account, Currency


class Command(BaseCommand):
    """Create a staff (administrator) account with an opening balance."""

    help = "Create an administrator account from arguments or environment variables."

    def add_arguments(self, parser) -> None:
        """Accept the identity, an optional password, a name and a currency."""
        parser.add_argument("username", nargs="?", default=None)
        parser.add_argument("email", nargs="?", default=None)
        parser.add_argument("--password", default=None)
        parser.add_argument("--first-name", default=None)
        parser.add_argument("--last-name", default=None)
        parser.add_argument(
            "--currency",
            default=Currency.GBP,
            choices=[code for code, _label in Currency.choices],
            help="Currency of the new account (default GBP).",
        )

    def handle(self, *args, **options) -> None:
        """Create the account unless it already exists."""
        username = options["username"] or os.environ.get("SECOND_ADMIN_USERNAME", "")
        email = options["email"] or os.environ.get("SECOND_ADMIN_EMAIL", "")
        password = options["password"] or os.environ.get("SECOND_ADMIN_PASSWORD", "")
        first_name = (
            options["first_name"]
            or os.environ.get("SECOND_ADMIN_FIRST_NAME", "")
            or "Primary"
        )
        last_name = (
            options["last_name"]
            or os.environ.get("SECOND_ADMIN_LAST_NAME", "")
            or "Administrator"
        )

        if not username or not email:
            raise CommandError(
                "Provide a username and email, or set SECOND_ADMIN_USERNAME and "
                "SECOND_ADMIN_EMAIL."
            )
        if len(password) < 8:
            raise CommandError("Set a password of at least 8 characters.")

        user_model = get_user_model()
        existing = user_model.objects.filter(username=username).first()

        if existing is not None:
            # Re-running at start-up keeps the account in step with the
            # environment.  A normal account that happens to share the
            # username is never promoted: the platform only manages accounts
            # it created itself (staff accounts with the same e-mail).
            if not existing.is_staff or existing.email.lower() != email.lower():
                raise CommandError(
                    f"The username {username!r} is already used by another account."
                )
            existing.set_password(password)
            existing.is_active = True
            existing.is_superuser = True
            existing.first_name = first_name
            existing.last_name = last_name
            existing.save(
                update_fields=[
                    "password",
                    "is_active",
                    "is_superuser",
                    "first_name",
                    "last_name",
                ]
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Administrator {existing.username} updated from the environment."
                )
            )
            return

        if user_model.objects.filter(email__iexact=email).exists():
            raise CommandError(f"The email {email!r} is already registered.")

        user = user_model(
            username=username,
            email=email,
            is_staff=True,
            is_superuser=True,
            is_active=True,
            first_name=first_name,
            last_name=last_name,
        )
        user.initial_currency = options["currency"]
        user.set_password(password)
        user.save()

        # The signal creates the account; guard in case it is ever disabled.
        if not Account.objects.filter(user=user).exists():
            Account.objects.create(user=user, currency=options["currency"])

        self.stdout.write(
            self.style.SUCCESS(f"Administrator {user.username} created.")
        )
