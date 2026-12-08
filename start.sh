#!/usr/bin/env bash
set -euo pipefail

echo "==> Applying database migrations"
python manage.py migrate --noinput

echo "==> Ensuring the demonstration dataset exists"
python manage.py seed_demo_data || echo "    (demo data skipped)"

if [ -n "${ADMIN_PASSWORD:-}" ]; then
    echo "==> Replacing the seeded administrator password from ADMIN_PASSWORD"
    python manage.py set_admin_password admin1
fi

if [ -n "${SECOND_ADMIN_USERNAME:-}" ] && [ -n "${SECOND_ADMIN_EMAIL:-}" ] && [ -n "${SECOND_ADMIN_PASSWORD:-}" ]; then
    echo "==> Creating the permanent administrator ${SECOND_ADMIN_USERNAME}"
    python manage.py create_administrator "${SECOND_ADMIN_USERNAME}" \
        "${SECOND_ADMIN_EMAIL}" \
        --first-name "${SECOND_ADMIN_FIRST_NAME:-Primary}" \
        --last-name "${SECOND_ADMIN_LAST_NAME:-Administrator}" \
        || echo "    (administrator already present)"
fi

if [ "${DISABLE_DEFAULT_ADMIN:-0}" = "1" ]; then
    echo "==> Retiring the seeded admin1 account"
    python manage.py deactivate_account admin1 || echo "    (admin1 left active)"
fi

echo "==> Starting gunicorn on port ${PORT:-8000}"
exec gunicorn webapps2024.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout 60 \
    --access-logfile - \
    --error-logfile -
