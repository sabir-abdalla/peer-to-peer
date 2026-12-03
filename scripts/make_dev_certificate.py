#!/usr/bin/env python
"""
Generate a self-signed certificate for the local HTTPS development server.

``python manage.py runhttps`` needs a certificate chain and a private key in
``certs/``.  This script creates them with the ``openssl`` command-line tool and
deliberately has no third-party Python dependency (no ``cryptography``, no
``trustme``), so it runs on a bare interpreter.

Usage::

    python scripts/make_dev_certificate.py
    python scripts/make_dev_certificate.py --force
    python scripts/make_dev_certificate.py --days 30

The certificate is written to ``certs/dev-cert.pem`` and the private key to
``certs/dev-key.pem`` (both are ignored by git).  Generation is idempotent: an
existing pair is left untouched unless ``--force`` is given.

``openssl`` is looked up on ``PATH`` first and then in the usual Windows
install locations (Git for Windows ships one).  If it cannot be found, the
script prints precise installation instructions, including the ``mkcert``
alternative, and exits with a non-zero status rather than leaving a broken
certificate behind.

The generated certificate is self-signed: browsers and HTTP clients will warn
until it is explicitly trusted (``requests`` users can pass ``verify=False``
for local testing).  It must never be used outside development.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

#: Project root, i.e. the directory that holds ``manage.py``.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

#: Directory that receives the certificate and key (ignored by git).
CERTIFICATE_DIR = PROJECT_ROOT / "certs"

#: Default certificate output path.
DEFAULT_CERTFILE = CERTIFICATE_DIR / "dev-cert.pem"

#: Default private-key output path.
DEFAULT_KEYFILE = CERTIFICATE_DIR / "dev-key.pem"

#: Default validity of the generated certificate, in days.
DEFAULT_DAYS = 365

#: Subject common name; ``localhost`` is what the browser will show.
SUBJECT = "/CN=localhost"

#: Subject alternative names: both spellings of the local development host.
SUBJECT_ALT_NAME = "DNS:localhost,IP:127.0.0.1"

#: Well-known Windows locations, checked when ``openssl`` is not on ``PATH``.
WINDOWS_OPENSSL_LOCATIONS = (
    Path(r"C:\Program Files\Git\usr\bin\openssl.exe"),
    Path(r"C:\Program Files\OpenSSL-Win64\bin\openssl.exe"),
    Path(r"C:\Program Files\OpenSSL-Win32\bin\openssl.exe"),
)

#: Shown when no usable ``openssl`` executable can be found.
MISSING_OPENSSL_HELP = """
OpenSSL was not found, so the development certificate cannot be generated.

Install OpenSSL (or mkcert) and run this script again:

  * OpenSSL for Windows (Win64 light installer):
        winget install --id ShiningLight.OpenSSL.Light
    Open a new terminal afterwards so that PATH is refreshed.

  * Chocolatey:
        choco install openssl

  * Git for Windows already includes OpenSSL; either add
        C:\\Program Files\\Git\\usr\\bin
    to PATH, or run this script from "Git Bash".

  * mkcert installs a locally-trusted root certificate authority instead:
        winget install --id FiloSottile.mkcert
        mkcert -install
        mkcert -key-file certs/dev-key.pem -cert-file certs/dev-cert.pem ^
            localhost 127.0.0.1
"""


def find_openssl() -> str | None:
    """Return the ``openssl`` executable, or ``None`` if it is not installed."""
    executable = shutil.which("openssl")
    if executable:
        return executable
    for candidate in WINDOWS_OPENSSL_LOCATIONS:
        if candidate.is_file():
            return str(candidate)
    return None


def build_command(
    executable: str, certfile: Path, keyfile: Path, days: int
) -> list[str]:
    """Return the ``openssl`` command line that creates the certificate pair."""
    return [
        executable,
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        str(keyfile),
        "-out",
        str(certfile),
        "-days",
        str(days),
        "-subj",
        SUBJECT,
        "-addext",
        f"subjectAltName={SUBJECT_ALT_NAME}",
    ]


def generate(certfile: Path, keyfile: Path, days: int) -> int:
    """
    Create ``certfile`` and ``keyfile`` with ``openssl``.

    Returns:
        The process exit status: ``0`` on success, ``1`` on any failure (the
        caller prints the diagnosis).
    """
    executable = find_openssl()
    if executable is None:
        print(MISSING_OPENSSL_HELP, file=sys.stderr)
        return 1

    certfile.parent.mkdir(parents=True, exist_ok=True)
    keyfile.parent.mkdir(parents=True, exist_ok=True)

    command = build_command(executable, certfile, keyfile, days)
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        print(
            f"openssl failed to create the certificate (exit {exc.returncode}).",
            file=sys.stderr,
        )
        if exc.stderr:
            print(exc.stderr, file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Could not run {executable}: {exc}", file=sys.stderr)
        return 1

    missing = [str(path) for path in (certfile, keyfile) if not path.is_file()]
    if missing:
        print(
            f"openssl reported success but did not create: {', '.join(missing)}",
            file=sys.stderr,
        )
        return 1

    # Keep the private key private where the platform supports POSIX modes.
    try:
        keyfile.chmod(0o600)
    except OSError:
        pass  # Windows derives file permissions from the file system.

    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command-line arguments for the script."""
    default_certfile = DEFAULT_CERTFILE.relative_to(PROJECT_ROOT).as_posix()
    default_keyfile = DEFAULT_KEYFILE.relative_to(PROJECT_ROOT).as_posix()
    parser = argparse.ArgumentParser(
        description="Generate a self-signed certificate for the local HTTPS server."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing certificate and key",
    )
    parser.add_argument(
        "--certfile",
        type=Path,
        default=DEFAULT_CERTFILE,
        help=f"certificate output path (default {default_certfile})",
    )
    parser.add_argument(
        "--keyfile",
        type=Path,
        default=DEFAULT_KEYFILE,
        help=f"private-key output path (default {default_keyfile})",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS,
        help=f"certificate validity in days (default {DEFAULT_DAYS})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the certificate generator and return a process exit status."""
    args = parse_args(argv)
    certfile: Path = args.certfile
    keyfile: Path = args.keyfile
    if not certfile.is_absolute():
        certfile = PROJECT_ROOT / certfile
    if not keyfile.is_absolute():
        keyfile = PROJECT_ROOT / keyfile

    if certfile.is_file() and keyfile.is_file() and not args.force:
        print(f"Certificate already exists: {certfile}")
        print(f"Private key already exists: {keyfile}")
        print("Nothing to do; pass --force to replace them.")
        return 0

    if args.days < 1:
        print("--days must be a positive number of days.", file=sys.stderr)
        return 1

    status = generate(certfile, keyfile, args.days)
    if status == 0:
        print("Created a self-signed development certificate.")
        print(f"  Certificate: {certfile}")
        print(f"  Private key: {keyfile}")
        print(f"  Valid for:   {args.days} days (CN=localhost, {SUBJECT_ALT_NAME})")
        print()
        print("Start the HTTPS server with:")
        print("  python manage.py runhttps")
        print("Then open https://127.0.0.1:8443/webapps2026/ and accept the warning.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
