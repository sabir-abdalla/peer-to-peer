"""Application configuration for the currency-conversion REST service."""

from django.apps import AppConfig


class RestapiConfig(AppConfig):
    """The stateless currency conversion web service."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "restapi"
    verbose_name = "Currency conversion service"
