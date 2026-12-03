# Deploying Peer-to-Peer

## What GitHub can and cannot do

GitHub stores the code and can *trigger* a deployment, but **GitHub Pages only
serves static files**. This is a Django application: it needs a running Python
process, a writable SQLite database and server-side sessions, none of which
Pages can provide. So the deployment has two parts:

```
GitHub repository  ──push──►  Python host (builds + runs Django)  ──►  HTTPS URL
   (the code)                    Render / Railway / Fly / PythonAnywhere
```

Every platform below deploys automatically from the GitHub repository: push to
`main` and it rebuilds. The ready-made GitHub Actions workflow in `docs/ci-workflow.yml` runs the
test suite on every push; copy it to `.github/workflows/ci.yml` in the GitHub
web editor (the command line needs a token with the `workflow` scope).

## What the repository already contains

| File | Purpose |
|---|---|
| `requirements.txt` | Django, crispy forms, requests, **gunicorn**, **whitenoise** |
| `build.sh` | `pip install -r requirements.txt` + `collectstatic` |
| `start.sh` | `migrate` + seed demo data + `gunicorn` |
| `render.yaml` | Render blueprint (web service, HTTPS, generated secret key) |
| `.env.example` | every environment variable, with comments |
| `docs/ci-workflow.yml` | ready-made GitHub Actions workflow (tests on every push) |

Settings read the platform's public URL (`RENDER_EXTERNAL_URL` or
`PUBLIC_BASE_URL`) and automatically add it to `ALLOWED_HOSTS`,
`CSRF_TRUSTED_ORIGINS` and the conversion-service address, so there is no
per-platform code.

---

## Option A — Render (recommended, one click)

Render runs the app on a small Linux instance, terminates TLS for you and gives
a free `https://<name>.onrender.com` address.

1. Push this repository to GitHub (already done: `sabir-abdalla/peer-to-peer`).
2. Sign in at <https://render.com> with GitHub.
3. **New → Blueprint**, pick the repository, click **Apply**.
   Render reads `render.yaml`: it installs the dependencies, collects the static
   files, runs the migrations and starts gunicorn.
4. Open `https://peer-to-peer-xxxx.onrender.com/webapps2026/`.

* **Free plan caveats:** the instance sleeps after 15 minutes idle (the first
  request afterwards takes ~30 s) and the filesystem is ephemeral, so the SQLite
  database is recreated on every deploy. `start.sh` re-seeds the demo data, so
  the site is never empty.
* **To keep registrations:** upgrade to Starter and attach a disk at
  `/var/data`, then set `DJANGO_DB_PATH=/var/data/webapps.db` (both blocks are in
  `render.yaml`, commented out).

## Option B — Railway

1. <https://railway.app> → **New project → Deploy from GitHub repo**.
2. Railway detects Python and runs the start command from `Procfile`
   (`web: bash start.sh`); if it asks, set the build command to `bash build.sh`.
3. Add a **volume** mounted at `/var/data` and the variable
   `DJANGO_DB_PATH=/var/data/webapps.db` so SQLite survives restarts.
4. Add `DJANGO_DEBUG=0`, `WEBAPPS_HTTPS=1` and a `DJANGO_SECRET_KEY`.
5. Generate a domain under **Settings → Networking**.

## Option C — Fly.io

Fly is the best fit when you want SQLite plus a volume on a small budget.

```bash
fly launch --no-deploy          # creates fly.toml; choose a region
fly volumes create data --size 1
# in fly.toml set  [mounts]  source = "data"  destination = "/var/data"
fly secrets set DJANGO_DEBUG=0 WEBAPPS_HTTPS=1 DJANGO_SECRET_KEY=$(openssl rand -hex 32)
fly secrets set DJANGO_DB_PATH=/var/data/webapps.db PUBLIC_BASE_URL=https://<app>.fly.dev
fly deploy
```

## Option D — PythonAnywhere (free, persistent disk)

The only free option that keeps the database across deploys, but it is manual:

1. Upload the repository (or `git clone` it in a Bash console).
2. Create a virtualenv, `pip install -r requirements.txt`.
3. Create a **Manual configuration** web app with Python 3.11 and a WSGI file
   that points at `webapps2024.wsgi`.
4. Add static mappings: `/webapps2026/static/` → `static/` (or use WhiteNoise
   and skip this).
5. Run `python manage.py migrate` in a console, then reload the web app.

## Option E — Heroku

The Heroku CLI is installed on this machine, but Heroku has no free tier any
more and needs a payment method. The same `Procfile` (`web: bash start.sh`)
works if you add one.

---

## Environment variables

| Variable | Production value | Why |
|---|---|---|
| `DJANGO_SECRET_KEY` | long random string | signs sessions and CSRF tokens |
| `DJANGO_DEBUG` | `0` | serves the custom error pages, hides tracebacks |
| `WEBAPPS_HTTPS` | `1` | SSL redirect, secure cookies, HSTS |
| `PUBLIC_BASE_URL` | `https://your-domain` | allowed hosts, CSRF origin, conversion service |
| `DJANGO_ALLOWED_HOSTS` | `your-domain` | only needed if it differs from the public URL |
| `DJANGO_DB_PATH` | `/var/data/webapps.db` | SQLite on the persistent volume |
| `CONVERSION_SERVICE_VERIFY` | `1` | verify the TLS certificate of the conversion service |
| `ADMIN_PASSWORD` | long random string | replaces the seeded `admin1/admin1` password on start-up |
| `SECOND_ADMIN_USERNAME` | e.g. `sabir` | creates your own administrator on start-up |
| `SECOND_ADMIN_EMAIL` | your e-mail | login address of that administrator |
| `SECOND_ADMIN_PASSWORD` | long random string | its password |
| `DISABLE_DEFAULT_ADMIN` | `1` | disables `admin1` once another administrator exists |

`render.yaml` sets the first four automatically (the secret key is generated by
Render).

## Administrators on a public deployment

The brief requires `admin1` / `admin1` after a fresh `migrate`, so the data
migration always creates it - locally that is exactly what a marker checks.
A public deployment should not keep that password, and `admin1` itself can be
retired once you have an administrator of your own:

1. Create your own administrator in the application (signed in as an
   administrator): **Administrator area → Register an administrator**.
2. Either set `DISABLE_DEFAULT_ADMIN=1` in the host's environment, or run
   `python manage.py deactivate_account admin1` on the server.

Disabling is used rather than deleting because `Transaction.sender` and
`Transaction.recipient` are protected foreign keys: deleting `admin1` would
delete its payment history. The account keeps its ledger rows and can no longer
sign in.

`start.sh` can do all of this automatically, so that an ephemeral free-tier
database is provisioned the same way on every boot:

| Variable | Effect |
|---|---|
| `ADMIN_PASSWORD` | replaces the `admin1` password |
| `SECOND_ADMIN_USERNAME` + `SECOND_ADMIN_EMAIL` + `SECOND_ADMIN_PASSWORD` | creates that administrator |
| `DISABLE_DEFAULT_ADMIN=1` | disables `admin1` after the above |

The command refuses to disable the last active administrator, so a deployment
cannot lock itself out.

## After the first deploy

1. Open `/webapps2026/login/` and sign in as `admin1` — with `ADMIN_PASSWORD`
   set (recommended) use that password, otherwise the seeded `admin1`.
2. **Register a new administrator and stop using the seeded password** — it is
   printed in the specification and in this repository.
3. Check `https://…/webapps2026/conversion/GBP/USD/100/` returns JSON, which
   proves the REST service is reachable from the running application.
4. Optional: `python manage.py check --deploy` with the production variables set.

## Local production rehearsal

Windows cannot run gunicorn (it needs `fcntl`), so rehearse the production
behaviour with Django's own server. WhiteNoise serves the collected static files
without the `--insecure` flag, exactly as it will on the host:

```bash
python manage.py collectstatic --noinput
DJANGO_DEBUG=0 python manage.py runserver 127.0.0.1:8001
```

On Linux (and therefore on every host above) the real command is:

```bash
bash start.sh
```
