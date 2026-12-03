#!/usr/bin/env bash
#
# Start command for a hosting platform.
#
# 1. Bring the database schema up to date.
# 2. Create the demonstration dataset on first boot (idempotent: it does
#    nothing when the accounts already exist), so a fresh deployment has
#    something to look at instead of an empty screen.
# 3. Hand over to gunicorn.
set -euo pipefail

echo "==> Applying database migrations"
python manage.py migrate --noinput

echo "==> Ensuring the demonstration dataset exists"
python manage.py seed_demo_data || echo "    (demo data skipped)"

echo "==> Starting gunicorn on port ${PORT:-8000}"
exec gunicorn webapps2024.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout 60 \
    --access-logfile - \
    --error-logfile -
