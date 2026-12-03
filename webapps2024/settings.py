"""
Django settings for the ``webapps2024`` online payment service.

The project is a simplified, multi-user PayPal-style payment service.  Every
setting that a marker or an operator may reasonably want to change is
documented below, and the security-sensitive settings can be switched with
environment variables so the same code base can run locally (plain HTTP) and
behind HTTPS in a deployed environment without editing files.

Environment variables
---------------------
``DJANGO_SECRET_KEY``
    Secret key used for cryptographic signing.  A throw-away development key is
    used when the variable is not set.
``DJANGO_DEBUG``
    ``1`` (default) enables debug mode, ``0`` disables it.
``DJANGO_ALLOWED_HOSTS``
    Comma separated list of host names that may serve the application.
``WEBAPPS_HTTPS``
    ``1`` turns on the HTTPS-only posture: SSL redirect, secure session and
    CSRF cookies, HSTS and the ``X-Forwarded-Proto`` header support.  It is
    off by default so that ``python manage.py runserver`` keeps working during
    development and marking; ``python manage.py runhttps`` sets it implicitly.
``CONVERSION_SERVICE_URL``
    Base URL of the currency-conversion REST service.  The business logic layer
    calls this service over HTTP, as required by the specification.  When the
    service cannot be reached the client falls back to an in-process
    calculation and logs a warning, so the payment flow never breaks.
"""

from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# BASE_DIR is the project root: the directory that holds manage.py, webapps.db,
# templates/ and the Django applications.
BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    """Return the boolean value of an environment variable."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# ``runhttps`` is our own HTTPS development server; it implies the HTTPS
# posture even when the operator did not export WEBAPPS_HTTPS.
_HTTPS_ENABLED = env_bool("WEBAPPS_HTTPS", False) or "runhttps" in sys.argv

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-webapps2024-development-key-do-not-use-in-production",
)

DEBUG = env_bool("DJANGO_DEBUG", True)

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver,[::1]"
    ).split(",")
    if host.strip()
]

# Hosting platforms tell the application its own public address:
#   Render  -> RENDER_EXTERNAL_URL / RENDER_EXTERNAL_HOSTNAME
#   others  -> PUBLIC_BASE_URL (set it yourself)
# The value is used for the allowed hosts, the CSRF origin and the address of
# the conversion service, so the same code runs unchanged locally and deployed.
PUBLIC_BASE_URL = (
    os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or ""
).rstrip("/")

_PLATFORM_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _PLATFORM_HOSTNAME and _PLATFORM_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_PLATFORM_HOSTNAME)

# The whole service is mounted below this path prefix (the context path).
# Every URL that the application generates - pages, static files and the REST
# service - is derived from it, so moving the service to another prefix is a
# one-line change here.
CONTEXT_PATH = "/webapps2026"

INSTALLED_APPS = [
    # ``django.contrib.admin`` is installed so the model registrations in the
    # apps' admin.py modules stay valid, but its URLs are deliberately not
    # mounted: administrators use the application's own restricted pages.
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # Third party
    "crispy_forms",
    "crispy_bootstrap5",
    # Local applications
    # The project package itself is registered so that Django discovers the
    # management commands that live in webapps2024/management/commands
    # (``runhttps``, the TLS development server).  It defines no models.
    "webapps2024",
    "register.apps.RegisterConfig",
    "payapp.apps.PayappConfig",
    "restapi.apps.RestapiConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise serves the collected static files in production, so the
    # application needs no separate web server for /webapps2026/static/.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # Clickjacking protection (X-Frame-Options: DENY).
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Content-Security-Policy and complementary hardening headers.
    "webapps2024.middleware.ContentSecurityPolicyMiddleware",
    "webapps2024.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "webapps2024.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # Adds ``unread_notification_count`` to every template so the
                # navigation bar can show a badge.
                "payapp.context_processors.notifications",
            ],
        },
    },
]

WSGI_APPLICATION = "webapps2024.wsgi.application"
ASGI_APPLICATION = "webapps2024.asgi.application"

# ---------------------------------------------------------------------------
# Database - SQLite, as required by the specification
# ---------------------------------------------------------------------------
# A hosting platform keeps the database on a persistent volume, so the path is
# configurable.  Locally it stays next to manage.py, as the brief requires.
DATABASE_PATH = os.environ.get("DJANGO_DB_PATH", str(BASE_DIR / "webapps.db"))

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATABASE_PATH,
        "OPTIONS": {
            # Wait instead of failing when two requests write concurrently.
            "timeout": 20,
            # Enforce foreign keys in SQLite.
            "init_command": "PRAGMA foreign_keys = ON;",
            # Take the write lock when the transaction begins rather than when
            # the first row is written.  Without this, two concurrent payments
            # could both read a balance before either writes it, and the loser
            # would fail with "database is locked" at commit time.  IMMEDIATE
            # makes the second transaction wait at BEGIN and then see the
            # committed balance, which is what the ACID guarantee requires.
            "transaction_mode": "IMMEDIATE",
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "register.User"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LOGIN_URL = "register:login"
LOGIN_REDIRECT_URL = "payapp:dashboard"
LOGOUT_REDIRECT_URL = "register:login"

# Keeps sessions reasonably short-lived; the service moves money.
SESSION_COOKIE_AGE = 60 * 60 * 8  # eight hours
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # the CSRF token is read by Django's JS-free forms
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "webapps2024.views.csrf_failure"

# ---------------------------------------------------------------------------
# Money and the conversion service
# ---------------------------------------------------------------------------
# Baseline opening balance in GB Pounds; other currencies are converted from it.
INITIAL_BALANCE_GBP = Decimal("1000.00")

# Base URL of the REST currency-conversion service.  The service is part of
# this project and therefore runs on the same host (see restapi/).  When the
# application is served over HTTPS, ``runhttps`` points this at its own TLS
# port so the business logic keeps talking HTTP(S) to the real service.  In a
# deployment the platform's public URL is used, so the service is called over
# the public HTTPS address exactly as the brief describes.
_DEFAULT_CONVERSION_URL = (
    f"{PUBLIC_BASE_URL}{CONTEXT_PATH}"
    if PUBLIC_BASE_URL
    else f"http://127.0.0.1:8000{CONTEXT_PATH}"
)
CONVERSION_SERVICE_URL = os.environ.get(
    "CONVERSION_SERVICE_URL", _DEFAULT_CONVERSION_URL
)
# Seconds to wait for the conversion service before falling back.
CONVERSION_SERVICE_TIMEOUT = float(os.environ.get("CONVERSION_SERVICE_TIMEOUT", "3"))
# Verify the service's TLS certificate.  It is off by default because the
# development certificate is self-signed; a deployment sets this to "1" and
# points requests at a trusted CA bundle.
CONVERSION_SERVICE_VERIFY = env_bool("CONVERSION_SERVICE_VERIFY", False)

# Origins allowed to submit POST requests (Django's CSRF protection).  The
# platform's own URL is added automatically; extra hosts can be listed in the
# environment variable, comma separated.
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if PUBLIC_BASE_URL and PUBLIC_BASE_URL not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(PUBLIC_BASE_URL)

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/London"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
STATIC_URL = f"{CONTEXT_PATH}/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# WhiteNoise compresses and fingerprints the collected files, then serves them
# from the application process.  ``CompressedStaticFilesStorage`` is used rather
# than the manifest variant so that a missing reference degrades to an
# un-fingerprinted URL instead of raising at render time.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
WHITENOISE_MAX_AGE = 60 * 60 * 24 * 30  # a month, safe for fingerprinted assets

# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------
# Sensible defaults that apply in every mode.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True  # legacy header, harmless and explicit
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024  # 2 MB is plenty for our forms

# Clickjacking, XSS and mixed-content hardening supplied by our middleware.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)
PERMISSIONS_POLICY = "geolocation=(), microphone=(), camera=()"

if _HTTPS_ENABLED:
    # HTTPS-only posture.  ``python manage.py runhttps`` (or WEBAPPS_HTTPS=1)
    # serves the application over TLS, so redirecting and marking cookies as
    # secure is correct and safe here.
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # 30 days
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------------------------------------------------------
# Crispy forms (Bootstrap 5 rendering)
# ---------------------------------------------------------------------------
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

# ---------------------------------------------------------------------------
# Messages -> Bootstrap alert classes (used by templates/base.html)
# ---------------------------------------------------------------------------
from django.contrib.messages import constants as message_constants  # noqa: E402

MESSAGE_TAGS = {
    message_constants.DEBUG: "secondary",
    message_constants.INFO: "info",
    message_constants.SUCCESS: "success",
    message_constants.WARNING: "warning",
    message_constants.ERROR: "danger",
}

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "restapi": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "payapp": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
