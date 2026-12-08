from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    """Return the boolean value of an environment variable."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


_HTTPS_ENABLED = env_bool("WEBAPPS_HTTPS", False) or "runhttps" in sys.argv

# core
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

PUBLIC_BASE_URL = (
    os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or ""
).rstrip("/")

_PLATFORM_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _PLATFORM_HOSTNAME and _PLATFORM_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_PLATFORM_HOSTNAME)


CONTEXT_PATH = "/webapps2026"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "crispy_forms",
    "crispy_bootstrap5",
    "webapps2024",
    "register.apps.RegisterConfig",
    "payapp.apps.PayappConfig",
    "restapi.apps.RestapiConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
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
                "payapp.context_processors.notifications",
            ],
        },
    },
]

WSGI_APPLICATION = "webapps2024.wsgi.application"
ASGI_APPLICATION = "webapps2024.asgi.application"

# database
DATABASE_PATH = os.environ.get("DJANGO_DB_PATH", str(BASE_DIR / "webapps.db"))

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATABASE_PATH,
        "OPTIONS": {
            "timeout": 20,
            "init_command": "PRAGMA foreign_keys = ON;",
            "transaction_mode": "IMMEDIATE",
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# authentication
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

SESSION_COOKIE_AGE = 60 * 60 * 8  # eight hours
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False 
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "webapps2024.views.csrf_failure"

# money
INITIAL_BALANCE_GBP = Decimal("1000.00")

_DEFAULT_CONVERSION_URL = (
    f"{PUBLIC_BASE_URL}{CONTEXT_PATH}"
    if PUBLIC_BASE_URL
    else f"http://127.0.0.1:8000{CONTEXT_PATH}"
)
CONVERSION_SERVICE_URL = os.environ.get(
    "CONVERSION_SERVICE_URL", _DEFAULT_CONVERSION_URL
)

CONVERSION_SERVICE_TIMEOUT = float(os.environ.get("CONVERSION_SERVICE_TIMEOUT", "3"))

CONVERSION_SERVICE_VERIFY = env_bool("CONVERSION_SERVICE_VERIFY", False)


CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if PUBLIC_BASE_URL and PUBLIC_BASE_URL not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(PUBLIC_BASE_URL)

# 
# internationalisation
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/London"
USE_I18N = True
USE_TZ = True

# static files
STATIC_URL = f"{CONTEXT_PATH}/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"


STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
WHITENOISE_MAX_AGE = 60 * 60 * 24 * 30  # a month, safe for fingerprinted assets

# security
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True  
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024  # 2 MB 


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

    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # 30 days
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

# messages -> bootstrap alert classes
from django.contrib.messages import constants as message_constants  

MESSAGE_TAGS = {
    message_constants.DEBUG: "secondary",
    message_constants.INFO: "info",
    message_constants.SUCCESS: "success",
    message_constants.WARNING: "warning",
    message_constants.ERROR: "danger",
}

# logging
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
