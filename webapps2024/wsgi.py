"""WSGI config for the webapps2024 project."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "webapps2024.settings")

application = get_wsgi_application()
