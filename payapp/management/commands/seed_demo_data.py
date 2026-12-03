"""
Populate the database with a realistic demonstration dataset.

The dataset exists so that the service can be reviewed - and marked - without
first having to invent several users and payments by hand.  It is deliberately
created through the same business-logic services the web application uses
(:mod:`payapp.services`), so every balance, ledger row and notification is
produced exactly as it would be by a real user.

Usage::

    python manage.py seed_demo_data
    python manage.py seed_demo_data --reset    # remove the demo users first

The command is idempotent: if the demo accounts already exist it does nothing.
All passwords are ``PeerToPeer123``; the accounts are:

=====================  ========  ==================================
Email                  Currency  Role in the demonstration
=====================  ========  ==================================
alice@example.com      GBP       sends, receives, has a pending request
bob@example.com        USD       receives across a currency boundary
carol@example.com      EUR       sends and requests in euros
dave@example.com       GBP       pays a request made by Alice
=====================  ========  ==================================
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from payapp.models import Notification, PaymentRequest, Transaction
from payapp.services import execute_payment, respond_to_request

DEMO_PASSWORD = "PeerToPeer123"

DEMO_USERS = (
    # username, first name, last name, email, currency
    ("alice", "Alice", "Turner", "alice@example.com", "GBP"),
    ("bob", "Bob", "Okafor", "bob@example.com", "USD"),
    ("carol", "Carol", "Nguyen", "carol@example.com", "EUR"),
    ("dave", "Dave", "Patel", "dave@example.com", "GBP"),
)


class Command(BaseCommand):
    """Create the demonstration users, payments and payment requests."""

    help = "Create a demonstration dataset (users, payments, requests, notifications)."

    def add_arguments(self, parser) -> None:
        """Register the ``--reset`` switch."""
        parser.add_argument(
            "--reset",
            action="store_true",
            help="delete the demo users (and their data) before seeding",
        )

    def _remove_demo_data(self, user_model) -> None:
        """
        Delete the demo users and everything that refers to them.

        ``Transaction.sender`` and ``Transaction.recipient`` use ``PROTECT`` so
        that the ledger cannot be destroyed by accident, which means the demo
        rows have to be removed explicitly and in dependency order: payment
        requests, then transactions, then the users (whose accounts and
        notifications cascade).
        """
        emails = [user[3] for user in DEMO_USERS]
        with transaction.atomic():
            users = user_model.objects.filter(email__in=emails)
            PaymentRequest.objects.filter(
                Q(requester__in=users) | Q(target__in=users)
            ).delete()
            Transaction.objects.filter(
                Q(sender__in=users) | Q(recipient__in=users)
            ).delete()
            removed = users.count()
            users.delete()
        self.stdout.write(
            f"Removed {removed} demo users with their payments, requests and notifications."
        )

    def handle(self, *args, **options) -> None:
        """Seed the dataset, printing a short summary of what was created."""
        User = get_user_model()

        if options["reset"]:
            self._remove_demo_data(User)

        if User.objects.filter(email=DEMO_USERS[0][3]).exists():
            self.stdout.write(
                self.style.WARNING(
                    "The demonstration dataset already exists; nothing to do. "
                    "Use --reset to recreate it."
                )
            )
            return

        users = {}
        for username, first_name, last_name, email, currency in DEMO_USERS:
            user = User(
                username=username,
                first_name=first_name,
                last_name=last_name,
                email=email,
            )
            # Read by the post_save signal, which opens the account.
            user.initial_currency = currency
            user.set_password(DEMO_PASSWORD)
            user.save()
            users[username] = user

        alice, bob, carol, dave = (
            users["alice"],
            users["bob"],
            users["carol"],
            users["dave"],
        )

        with transaction.atomic():
            # A small history that exercises same-currency and cross-currency
            # payments in both directions.
            execute_payment(alice, bob, Decimal("120.00"), "Concert tickets")
            execute_payment(bob, carol, Decimal("50.00"), "Dinner on Saturday")
            execute_payment(carol, alice, Decimal("75.00"), "Museum tickets")
            execute_payment(alice, carol, Decimal("30.00"), "Book I borrowed")

            # One request waiting for Alice, one waiting for Bob.
            pending_for_alice = PaymentRequest.objects.create(
                requester=bob,
                target=alice,
                amount=Decimal("45.00"),
                currency=bob.currency,
                note="Half of the hotel deposit",
            )
            PaymentRequest.objects.create(
                requester=carol,
                target=bob,
                amount=Decimal("80.00"),
                currency=carol.currency,
                note="Train fare",
            )

            # One request that Alice declines, and one that Dave settles.
            declined = PaymentRequest.objects.create(
                requester=dave,
                target=alice,
                amount=Decimal("20.00"),
                currency=dave.currency,
                note="Forgotten lunch money",
            )
            settled = PaymentRequest.objects.create(
                requester=alice,
                target=dave,
                amount=Decimal("60.00"),
                currency=alice.currency,
                note="Weekend cottage",
            )

            respond_to_request(declined, alice, "reject")
            respond_to_request(settled, dave, "pay")

            # Leave one notification read so the notifications page shows both
            # the unread and the earlier groups.
            first_notification = Notification.objects.filter(user=alice).first()
            if first_notification is not None:
                first_notification.is_read = True
                first_notification.save(update_fields=["is_read"])

        self.stdout.write(
            self.style.SUCCESS(
                "Demonstration dataset created.\n"
                f"  Users:     alice, bob, carol, dave (password {DEMO_PASSWORD})\n"
                f"  Admin:     admin1 / admin1\n"
                "  Payments:  4 (GBP, USD and EUR accounts, both directions)\n"
                "  Requests:  2 pending, 1 rejected, 1 paid\n"
                f"  Alice has a pending request from Bob #{pending_for_alice.pk}."
            )
        )

