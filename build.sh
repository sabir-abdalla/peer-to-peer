#!/usr/bin/env bash
#
# Build step for a hosting platform (Render, Railway, Fly, ...).
#
# Installing the dependencies and collecting the static files is everything the
# build needs; migrations run at start-up instead, because a persistent disk is
# only mounted when the service starts, not while it builds.
set -euo pipefail

echo "==> Installing dependencies"
pip install --upgrade pip
pip install -r requirements.txt

echo "==> Collecting static files"
python manage.py collectstatic --noinput

echo "==> Build complete"
