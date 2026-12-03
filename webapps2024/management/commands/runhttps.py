"""
``python manage.py runhttps`` — serve the application over TLS, locally.

The specification requires every interaction with users and administrators to
use HTTPS.  Django's development server speaks plain HTTP, and installing a
third-party server (gunicorn, uWSGI, nginx, ...) is unnecessary here, so this
command reuses Django's own development-server machinery and adds TLS:

* :meth:`django.core.servers.basehttp.WSGIServer.get_request` is overridden to
  complete an ``ssl.SSLContext.wrap_socket(..., server_side=True)`` handshake
  for every accepted connection before any HTTP bytes are read;
* :func:`django.core.servers.basehttp.run` then serves the WSGI application on
  that server class, with threading enabled.

Usage::

    python manage.py runhttps
    python manage.py runhttps 127.0.0.1:8443
    python manage.py runhttps 0.0.0.0:443 --certfile certs/dev-cert.pem \\
        --keyfile certs/dev-key.pem

The certificate and key default to ``certs/dev-cert.pem`` and
``certs/dev-key.pem``.  Generate them once with
``python scripts/make_dev_certificate.py``; this command deliberately does not
create a certificate on the fly, because a server that quietly generates its own
keys is a bad habit and hides which key is actually in use.

HTTPS posture
-------------
``settings.py`` enables the HTTPS-only settings (SSL redirect, secure session
and CSRF cookies, HSTS) when ``runhttps`` appears in ``sys.argv``.  This command
also exports ``WEBAPPS_HTTPS=1`` for any child process and applies the same
settings in-process, so the posture is correct even when the command is started
programmatically via :func:`django.core.management.call_command`, where neither
earlier signal fires.
"""

from __future__ import annotations

import os
import ssl
from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.management.base import BaseCommand, CommandError
from django.core.servers.basehttp import WSGIServer, run
from django.core.wsgi import get_wsgi_application

#: Address used when the operator does not pass ``ADDR:PORT``.
DEFAULT_ADDRESS = "127.0.0.1"
DEFAULT_PORT = 8443

#: Certificate and key, relative to the project root (``BASE_DIR``).
DEFAULT_CERTFILE = "certs/dev-cert.pem"
DEFAULT_KEYFILE = "certs/dev-key.pem"

#: Seconds a client gets to complete the TLS handshake before being dropped.
HANDSHAKE_TIMEOUT = 10.0

#: How long HSTS is advertised for, matching ``settings.py``.
HSTS_SECONDS = 60 * 60 * 24 * 30


def build_ssl_context(certfile: Path, keyfile: Path) -> ssl.SSLContext:
    """
    Return a server-side TLS context loaded with ``certfile`` and ``keyfile``.

    Raises:
        CommandError: if the certificate, the key or the passphrase cannot be
            loaded (for example because the certificate has expired or the key
            does not belong to it).
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.load_cert_chain(certfile=str(certfile), keyfile=str(keyfile))
    except (OSError, ssl.SSLError) as exc:
        raise CommandError(
            f"Could not load the certificate {certfile} and key {keyfile}: {exc}\n"
            "Generate a fresh development certificate with:\n"
            "    python scripts/make_dev_certificate.py --force"
        ) from exc
    return context


class TLSWSGIServer(WSGIServer):
    """
    Django's development WSGI server with TLS on every accepted connection.

    ``django.core.servers.basehttp.run`` builds the server class itself and
    cannot pass an SSL context to the constructor, so the context is supplied by
    a concrete subclass (see :func:`tls_server_class`).
    """

    #: The TLS context used for new connections; set by the concrete subclass.
    ssl_context: ssl.SSLContext

    def server_bind(self) -> None:
        """Bind the listening socket and tell WSGI that requests are secure."""
        super().server_bind()
        # wsgiref derives ``wsgi.url_scheme`` from the ``HTTPS`` environ key.
        # Without it Django would see plain HTTP and SECURE_SSL_REDIRECT would
        # bounce every request to itself, producing an endless redirect loop.
        self.base_environ["HTTPS"] = "1"
        self.base_environ["wsgi.url_scheme"] = "https"

    def get_request(self) -> tuple[ssl.SSLSocket, tuple[str, int]]:
        """Accept a connection and complete the TLS handshake before use."""
        raw_socket, address = super().get_request()
        raw_socket.settimeout(HANDSHAKE_TIMEOUT)
        try:
            tls_socket = self.ssl_context.wrap_socket(raw_socket, server_side=True)
        except ssl.SSLError:
            # A plain-HTTP client (or a client that rejects the self-signed
            # certificate) cannot be served; close the socket and let the
            # caller drop the request.  socketserver treats OSError from
            # get_request() as an aborted connection, so nothing is logged.
            raw_socket.close()
            raise
        tls_socket.settimeout(None)
        return tls_socket, address


def tls_server_class(ssl_context: ssl.SSLContext) -> type[WSGIServer]:
    """Return a :class:`TLSWSGIServer` subclass bound to ``ssl_context``."""
    return type("BoundTLSWSGIServer", (TLSWSGIServer,), {"ssl_context": ssl_context})


def parse_address(spec: str) -> tuple[str, int, bool]:
    """
    Split an ``ADDR:PORT`` argument into address, port and an IPv6 flag.

    Accepts ``127.0.0.1:8443``, ``localhost:8443`` and the bracketed IPv6 form
    ``[::1]:8443``.

    Raises:
        CommandError: if the argument is not a valid address and port.
    """
    if spec.startswith("["):
        host, _, remainder = spec.partition("]")
        host = host[1:]
        if not remainder.startswith(":"):
            raise CommandError(
                f"Expected ADDR:PORT, for example [::1]:{DEFAULT_PORT}; got {spec!r}."
            )
        port_text = remainder[1:]
        ipv6 = True
    else:
        host, separator, port_text = spec.rpartition(":")
        if not separator or not host:
            raise CommandError(
                f"Expected ADDR:PORT, for example {DEFAULT_ADDRESS}:{DEFAULT_PORT}; "
                f"got {spec!r}."
            )
        ipv6 = False

    try:
        port = int(port_text)
    except ValueError:
        raise CommandError(f"Invalid port in {spec!r}: {port_text!r}.") from None
    if not 1 <= port <= 65535:
        raise CommandError(f"Invalid port in {spec!r}: must be between 1 and 65535.")

    return host, port, ipv6


def https_settings_already_enabled() -> bool:
    """Return whether the HTTPS-only posture is currently active."""
    return bool(getattr(settings, "SECURE_SSL_REDIRECT", False))


def force_https_settings() -> None:
    """Apply the HTTPS-only posture defined by ``settings.py``."""
    settings.SECURE_SSL_REDIRECT = True
    settings.SESSION_COOKIE_SECURE = True
    settings.CSRF_COOKIE_SECURE = True
    settings.SECURE_HSTS_SECONDS = HSTS_SECONDS
    settings.SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    settings.SECURE_HSTS_PRELOAD = False


def project_path(value: str) -> Path:
    """Resolve ``value`` against the project root unless it is absolute."""
    path = Path(value)
    return path if path.is_absolute() else Path(settings.BASE_DIR) / path


class Command(BaseCommand):
    """Serve the WSGI application over TLS with Django's development server."""

    help = (
        "Serve the application over HTTPS using Django's development server "
        f"(default {DEFAULT_ADDRESS}:{DEFAULT_PORT})."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        """Register the ``ADDR:PORT`` argument and the TLS file options."""
        parser.add_argument(
            "address",
            nargs="?",
            default=f"{DEFAULT_ADDRESS}:{DEFAULT_PORT}",
            help=(
                "Address and port to listen on, for example 127.0.0.1:8443 "
                f"(default {DEFAULT_ADDRESS}:{DEFAULT_PORT})."
            ),
        )
        parser.add_argument(
            "--certfile",
            default=DEFAULT_CERTFILE,
            help=f"PEM certificate chain (default {DEFAULT_CERTFILE}).",
        )
        parser.add_argument(
            "--keyfile",
            default=DEFAULT_KEYFILE,
            help=f"PEM private key (default {DEFAULT_KEYFILE}).",
        )

    def handle(self, *args: str, **options: Any) -> None:
        """Validate the TLS files, then serve until interrupted."""
        os.environ["WEBAPPS_HTTPS"] = "1"

        if not https_settings_already_enabled():
            force_https_settings()

        certfile = project_path(options["certfile"])
        keyfile = project_path(options["keyfile"])
        self._require_file(certfile, "certificate")
        self._require_file(keyfile, "private key")

        address, port, ipv6 = parse_address(options["address"])
        ssl_context = build_ssl_context(certfile, keyfile)

        # The business logic calls the conversion REST service "in the standard
        # way, i.e., through HTTP".  When the application is served from this TLS
        # port, the client must call this same server, otherwise it would look
        # for the plain-HTTP development server on port 8000 and fall back to the
        # local rate table.  An explicit CONVERSION_SERVICE_URL always wins.
        if not os.environ.get("CONVERSION_SERVICE_URL"):
            settings.CONVERSION_SERVICE_URL = (
                f"https://127.0.0.1:{port}{settings.CONTEXT_PATH}"
            )
            settings.CONVERSION_SERVICE_VERIFY = False  # self-signed development certificate

        # Serve static files too, exactly as ``runserver`` does, so the HTTPS
        # demo page keeps its styling without a separate static server.
        application = StaticFilesHandler(get_wsgi_application())

        display_host = "127.0.0.1" if address in {"0.0.0.0", "::"} else address
        if ":" in display_host:
            display_host = f"[{display_host}]"

        self.stdout.write(
            self.style.SUCCESS(
                "Django HTTPS development server is running.\n"
                f"  URL:         https://{display_host}:{port}{settings.CONTEXT_PATH}/\n"
                f"  Certificate: {certfile}\n"
                f"  Key:         {keyfile}\n"
                "The certificate is self-signed: the browser will warn until it "
                "is trusted.\n"
                "Quit the server with CTRL-BREAK."
            )
        )
        self.stdout.flush()

        try:
            run(
                address,
                port,
                application,
                ipv6=ipv6,
                threading=True,
                server_cls=tls_server_class(ssl_context),
            )
        except KeyboardInterrupt:
            self.stdout.write("\nStopping the HTTPS server.")
        except OSError as exc:
            raise CommandError(
                f"Could not serve https://{display_host}:{port}/ : {exc}"
            ) from exc

    def _require_file(self, path: Path, description: str) -> None:
        """Raise a helpful :class:`CommandError` if ``path`` does not exist."""
        if not path.is_file():
            raise CommandError(
                f"The TLS {description} was not found: {path}\n"
                "Generate a development certificate once with:\n"
                "    python scripts/make_dev_certificate.py\n"
                "then start this server again."
            )
