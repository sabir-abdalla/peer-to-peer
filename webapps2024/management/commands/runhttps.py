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

#: address used when the operator does not pass ``ADDR:PORT``.
DEFAULT_ADDRESS = "127.0.0.1"
DEFAULT_PORT = 8443

#: certificate and key, relative to the project root (``BASE_DIR``).
DEFAULT_CERTFILE = "certs/dev-cert.pem"
DEFAULT_KEYFILE = "certs/dev-key.pem"

#: seconds a client gets to complete the TLS handshake before being dropped.
HANDSHAKE_TIMEOUT = 10.0

#: how long HSTS is advertised for, matching ``settings.py``.
HSTS_SECONDS = 60 * 60 * 24 * 30


def build_ssl_context(certfile: Path, keyfile: Path) -> ssl.SSLContext:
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

    ssl_context: ssl.SSLContext

    def server_bind(self) -> None:
        """Bind the listening socket and tell WSGI that requests are secure."""
        super().server_bind()
        self.base_environ["HTTPS"] = "1"
        self.base_environ["wsgi.url_scheme"] = "https"

    def get_request(self) -> tuple[ssl.SSLSocket, tuple[str, int]]:
        """Accept a connection and complete the TLS handshake before use."""
        raw_socket, address = super().get_request()
        raw_socket.settimeout(HANDSHAKE_TIMEOUT)
        try:
            tls_socket = self.ssl_context.wrap_socket(raw_socket, server_side=True)
        except ssl.SSLError:
            raw_socket.close()
            raise
        tls_socket.settimeout(None)
        return tls_socket, address


def tls_server_class(ssl_context: ssl.SSLContext) -> type[WSGIServer]:
    """Return a :class:`TLSWSGIServer` subclass bound to ``ssl_context``."""
    return type("BoundTLSWSGIServer", (TLSWSGIServer,), {"ssl_context": ssl_context})


def parse_address(spec: str) -> tuple[str, int, bool]:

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
    return bool(getattr(settings, "SECURE_SSL_REDIRECT", False))


def force_https_settings() -> None:
    settings.SECURE_SSL_REDIRECT = True
    settings.SESSION_COOKIE_SECURE = True
    settings.CSRF_COOKIE_SECURE = True
    settings.SECURE_HSTS_SECONDS = HSTS_SECONDS
    settings.SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    settings.SECURE_HSTS_PRELOAD = False


def project_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else Path(settings.BASE_DIR) / path


class Command(BaseCommand):

    help = (
        f"(default {DEFAULT_ADDRESS}:{DEFAULT_PORT})."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "address",
            nargs="?",
            default=f"{DEFAULT_ADDRESS}:{DEFAULT_PORT}",
            help=(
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
        os.environ["WEBAPPS_HTTPS"] = "1"

        if not https_settings_already_enabled():
            force_https_settings()

        certfile = project_path(options["certfile"])
        keyfile = project_path(options["keyfile"])
        self._require_file(certfile, "certificate")
        self._require_file(keyfile, "private key")

        address, port, ipv6 = parse_address(options["address"])
        ssl_context = build_ssl_context(certfile, keyfile)

        if not os.environ.get("CONVERSION_SERVICE_URL"):
            settings.CONVERSION_SERVICE_URL = (
                f"https://127.0.0.1:{port}{settings.CONTEXT_PATH}"
            )
            settings.CONVERSION_SERVICE_VERIFY = False 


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
        if not path.is_file():
            raise CommandError(
                f"The TLS {description} was not found: {path}\n"
                "Generate a development certificate once with:\n"
                "    python scripts/make_dev_certificate.py\n"
                "then start this server again."
            )
