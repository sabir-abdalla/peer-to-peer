"""
Security middleware for the payment service.

``django.middleware.security.SecurityMiddleware`` already covers HSTS, SSL
redirects and ``X-Content-Type-Options``.  The two middleware classes below add
the headers that Django does not add by default:

``ContentSecurityPolicyMiddleware``
    A strict Content-Security-Policy.  Inline scripts are forbidden, which is a
    second line of defence against cross-site scripting (XSS): even if an
    attacker injected a ``<script>`` tag, the browser would refuse to run it.
    ``frame-ancestors 'none'`` complements ``X-Frame-Options`` for clickjacking.
``SecurityHeadersMiddleware``
    A small set of defence-in-depth headers (Permissions-Policy and
    Cross-Origin-Opener-Policy).

Neither class stores state, so both are cheap to run on every request.
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponse


class ContentSecurityPolicyMiddleware:
    """Attach a Content-Security-Policy header to every response."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.policy = getattr(
            settings,
            "CONTENT_SECURITY_POLICY",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'",
        )

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", self.policy)
        return response


class SecurityHeadersMiddleware:
    """Attach defence-in-depth headers that Django does not set itself."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.permissions_policy = getattr(settings, "PERMISSIONS_POLICY", "")

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        if self.permissions_policy:
            response.headers.setdefault("Permissions-Policy", self.permissions_policy)
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        return response
