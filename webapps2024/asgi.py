"""ASGI config for the webapps2024 project."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "webapps2024.settings")

application = get_asgi_application()
