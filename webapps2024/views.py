"""
Project level error views.

Django resolves the handlers declared in ``webapps2024/urls.py`` when an error
occurs.  Keeping them here (rather than relying on the defaults) guarantees
that every error page is rendered with the project's own Bootstrap template and
that no internal detail leaks to the browser.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def permission_denied(request: HttpRequest, exception=None) -> HttpResponse:
    """Render the 403 page when an authenticated user lacks permission."""
    return render(request, "403.html", status=403)


def page_not_found(request: HttpRequest, exception=None) -> HttpResponse:
    """Render the 404 page."""
    return render(request, "404.html", status=404)


def server_error(request: HttpRequest) -> HttpResponse:
    """Render the 500 page."""
    return render(request, "500.html", status=500)


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    """Render a friendly page when CSRF verification fails."""
    return render(request, "403_csrf.html", {"reason": reason}, status=403)
