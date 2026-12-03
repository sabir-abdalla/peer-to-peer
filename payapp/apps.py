"""Application configuration for the payment application."""

from django.apps import AppConfig


class PayappConfig(AppConfig):
    """Payments, payment requests, notifications and the admin area."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "payapp"
    verbose_name = "Payments"
