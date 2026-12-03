"""
Seed the initial administrator required by the specification.

"Upon activating the models, a single administrator account (username: admin1,
password: admin1) must be present."  A data migration is the right place for
this: it runs exactly once, on every deployment, including a fresh clone where
only ``python manage.py migrate`` is executed.

The account is created with a properly hashed password and a GBP account whose
opening balance equals the project baseline.  The balance is written literally
rather than imported from application code so that this migration keeps
producing the same data even if the rates change years from now.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.db import migrations

ADMIN_USERNAME = "admin1"
ADMIN_PASSWORD = "admin1"
ADMIN_EMAIL = "admin1@webapps2024.local"
OPENING_BALANCE_GBP = Decimal("1000.00")


def create_default_administrator(apps, schema_editor):
    """Create ``admin1`` (and its account) if it does not already exist."""
    User = apps.get_model("register", "User")
    Account = apps.get_model("register", "Account")

    if User.objects.filter(username=ADMIN_USERNAME).exists():
        return

    administrator = User.objects.create(
        username=ADMIN_USERNAME,
        email=ADMIN_EMAIL,
        first_name="System",
        last_name="Administrator",
        is_staff=True,
        is_superuser=True,
        is_active=True,
        password=make_password(ADMIN_PASSWORD),
    )
    Account.objects.create(
        user=administrator,
        currency="GBP",
        balance=OPENING_BALANCE_GBP,
    )


def remove_default_administrator(apps, schema_editor):
    """Remove the seeded administrator when the migration is reversed."""
    User = apps.get_model("register", "User")
    User.objects.filter(username=ADMIN_USERNAME, email=ADMIN_EMAIL).delete()


class Migration(migrations.Migration):
    """Data migration: seed ``admin1`` with a GBP account."""

    dependencies = [
        ("register", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_default_administrator, remove_default_administrator),
    ]
