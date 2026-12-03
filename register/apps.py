"""Application configuration for the registration application."""

from django.apps import AppConfig


class RegisterConfig(AppConfig):
    """Registration, authentication and account creation."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "register"
    verbose_name = "Registration and accounts"

    def ready(self) -> None:
        """Connect the signal handlers that create accounts for new users."""
        from . import signals  # noqa: F401  (import for the side effect)
