from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from register.models import User


class Command(BaseCommand):

    help = "Disable an account so it can no longer sign in."

    def add_arguments(self, parser) -> None:
        parser.add_argument("username", help="Account to disable.")
        parser.add_argument(
            "--reason",
            default="retired after the primary administrator was created",
            help="Why the account is being disabled (shown in the output).",
        )

    def handle(self, *args, **options) -> None:
        username = options["username"]
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist as exc:
            raise CommandError(f"No account called {username!r} exists.") from exc

        if not user.is_active:
            self.stdout.write(f"{username} is already disabled.")
            return

        if user.is_staff:
            remaining = User.objects.filter(is_staff=True, is_active=True).exclude(
                pk=user.pk
            )
            if not remaining.exists():
                raise CommandError(
                    "Refusing to disable the last active administrator: create "
                    "another one first, or the deployment cannot be managed."
                )

        user.is_active = False
        user.save(update_fields=["is_active"])
        self.stdout.write(
            self.style.SUCCESS(f"{username} disabled ({options['reason']}).")
        )
