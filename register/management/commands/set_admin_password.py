from __future__ import annotations

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):

    help = (
        "Set an account's password from the ADMIN_PASSWORD environment variable "
        "(used by the hosting platform to replace the seeded admin1/admin1)."
    )

    def add_arguments(self, parser) -> None:

        parser.add_argument(
            "username",
            nargs="?",
            default="admin1",
            help="Account to update (default: admin1).",
        )
        parser.add_argument(
            "--password",
            default=None,
            help="Password to set; defaults to the ADMIN_PASSWORD variable.",
        )

    def handle(self, *args, **options) -> None:
        password = options["password"] or os.environ.get("ADMIN_PASSWORD", "")
        if not password:
            raise CommandError(
                "No password supplied: set ADMIN_PASSWORD or pass --password."
            )
        if len(password) < 8:
            raise CommandError("The password must be at least 8 characters long.")

        user_model = get_user_model()
        try:
            user = user_model.objects.get(username=options["username"])
        except user_model.DoesNotExist as exc:
            raise CommandError(
                f"No account called {options['username']!r} exists."
            ) from exc

        user.set_password(password)
        user.save(update_fields=["password"])
        self.stdout.write(
            self.style.SUCCESS(f"Password updated for {user.username}.")
        )
