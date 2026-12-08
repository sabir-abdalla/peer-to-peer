from django.apps import AppConfig


class RegisterConfig(AppConfig):

    default_auto_field = "django.db.models.BigAutoField"
    name = "register"
    verbose_name = "Registration and accounts"

    def ready(self) -> None:
        from . import signals  # noqa: F401  (import for the side effect)
