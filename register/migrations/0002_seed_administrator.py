from __future__ import annotations

from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.db import migrations

ADMIN_USERNAME = "admin1"
ADMIN_PASSWORD = "admin1"
ADMIN_EMAIL = "admin1@webapps2024.local"
OPENING_BALANCE_GBP = Decimal("1000.00")


def create_default_administrator(apps, schema_editor):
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
    User = apps.get_model("register", "User")
    User.objects.filter(username=ADMIN_USERNAME, email=ADMIN_EMAIL).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("register", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_default_administrator, remove_default_administrator),
    ]
