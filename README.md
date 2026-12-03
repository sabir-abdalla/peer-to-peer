# Peer-to-Peer — web-based payment service

A multi-user, web-based payment service built with Django 5.2 for the
*Web Applications* coursework. It is a deliberately simplified PayPal: registered
users hold a single account in GB Pounds, US Dollars or Euros, send money to each
other's registered e-mail addresses, request money, and track everything that
happens to their account. Administrators can see every account and every
transaction and can create further administrators. Currency conversion is
provided by a separate REST resource with hard-coded rates.

**Live demo:** <https://peer-to-peer-k9lp.onrender.com/webapps2026/> — the free
hosting tier sleeps after 15 minutes of inactivity, so the first request can
take about half a minute.

The service is mounted at the context path **`/webapps2026`** — one setting,
`CONTEXT_PATH` in `webapps2024/settings.py`, drives every URL, including the
static files and the REST service.

All money is pretend: no bank account, card or payment network is ever contacted.

---

## 1. Quick start

From this directory (the one containing `manage.py`):

```bash
python -m venv .venv                      # already created in this copy
.venv\Scripts\activate                    # Windows;  source .venv/bin/activate elsewhere
pip install -r requirements.txt

python manage.py migrate                  # creates webapps.db and the admin1 account
python manage.py seed_demo_data           # optional: four demo users and a payment history
python manage.py runserver                # http://127.0.0.1:8000/webapps2026/
```

For the HTTPS deployment (what the brief requires), generate a local
certificate once and serve over TLS:

```bash
python scripts/make_dev_certificate.py
python manage.py runhttps                 # https://127.0.0.1:8443/webapps2026/
```

The browser will warn about the self-signed certificate; that is expected for a
local demonstration certificate.

### Deploying it

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/sabir-abdalla/peer-to-peer)

The repository is ready to deploy: `render.yaml` (one-click Render blueprint),
`build.sh`/`start.sh`, a `Procfile`, WhiteNoise for static files and gunicorn as
the server. GitHub Pages cannot host this application — it serves static files
only, while Django needs a Python process — so GitHub stores the code and the
host runs it. Full instructions, including Railway, Fly.io and PythonAnywhere,
are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

```bash
# what the host runs:
bash build.sh     # pip install + collectstatic
bash start.sh     # migrate + seed demo data + gunicorn
```

### Accounts

| Who | Username / password | Currency |
|---|---|---|
| Administrator (created by `migrate`) | `admin1` / `admin1` | GBP |
| Demo user | `alice` / `PeerToPeer123` | GBP |
| Demo user | `bob` / `PeerToPeer123` | USD |
| Demo user | `carol` / `PeerToPeer123` | EUR |
| Demo user | `dave` / `PeerToPeer123` | GBP |

`seed_demo_data` also creates four payments in both directions, two pending
payment requests, one rejected request and one paid request, so every page has
realistic content. Use `--reset` to recreate the dataset.

New users always start with the £1,000.00 baseline converted into their chosen
currency at the fixed rates below: £1,000.00 (GBP), $1,270.00 (USD) or
€1,170.00 (EUR).

---

## 2. What the application does

**Registration and accounts**
* Sign-up collects username, first name, last name, unique e-mail address,
  password and account currency; the account is opened automatically with the
  converted opening balance.
* Login, logout (POST-only) and session management use Django's authentication
  framework; every other page requires a session.

**Payments**
* *Send money* to a registered e-mail address. The payment is immediate and is
  executed inside one database transaction: both balances, the ledger row and
  the notifications commit together or not at all.
* Insufficient funds, unknown recipients, self-payments and malformed amounts
  are rejected before any balance changes.
* Cross-currency payments are converted by the REST service; the ledger keeps
  both the debited amount (sender's currency) and the credited amount
  (recipient's currency) together with the rate that was applied.

**Payment requests**
* *Request money* from another registered user, who sees it on their dashboard,
  in their notifications and in a dedicated request page.
* The person asked can pay it (the requested amount is what the requester
  receives, in the requester's currency) or decline it. Either way the requester
  is notified and the request is closed.

**History and notifications**
* A transaction page shows payments sent, payments received, requests sent and
  requests received, with dates, counterparties, amounts, converted amounts,
  references and notes.
* Every payment, request, rejection and settlement produces a notification with
  its own read/unread state.

**Administration**
* The administrator overview shows money held per currency, account counts,
  pending requests and the latest movements.
* All user accounts (with search), all transactions and all payment requests are
  visible to administrators only.
* Administrators create new administrators from a dedicated page; ordinary
  users cannot reach any administrator URL (403) and anonymous visitors are sent
  to the login page.

### Interface

The pages are built with Bootstrap 5.3 (vendored in `static/vendor`, so the
service works offline) and crispy forms on top of a small design system in
`static/css/app.css`:

* money is right-aligned with tabular figures, dates and references use a mono
  treatment, and every column header is sentence case;
* each semantic colour has exactly one hue (teal for primary actions, indigo for
  administration, amber for pending, red for money out and destructive actions);
* every field has a visible label with an example placeholder, every empty state
  offers the next action, and destructive controls sit away from the primary one;
* the interface is a single light theme: `color-scheme: light` (and the matching
  meta tag) keeps native controls, scrollbars and pickers light even when the
  operating system prefers dark.

Screenshots of the main pages are in `docs/screenshots/`.

---

## 3. The currency conversion REST service

A separate, stateless resource with hard-coded rates in `restapi/rates.py`:

| Rate | Value |
|---|---|
| £1 → USD | 1.27 |
| £1 → EUR | 1.17 |
| every other pair | derived from those two |

Only `GET` is accepted.

```
GET /webapps2026/conversion/GBP/USD/100/
200 {"currency1": "GBP", "currency2": "USD", "rate": "1.27000000",
     "amount": "100.00", "converted_amount": "127.00"}

GET /webapps2026/conversion/GBP/USD/
200 {"currency1": "GBP", "currency2": "USD", "rate": "1.27000000"}

GET /webapps2026/conversion/GBP/CHF/100/
400 {"error": "Unsupported currency: CHF.",
     "supported_currencies": ["GBP", "USD", "EUR"]}

POST /webapps2026/conversion/GBP/USD/100/
405 {"error": "Only GET is allowed."}
```

Amounts and rates are serialised as decimal **strings**, so no floating-point
rounding can occur. Currency codes are case-insensitive.

The business logic reaches the service over HTTP through `restapi/client.py`
(you can see the `GET /webapps2026/conversion/...` request in the server log
while a registration or payment is processed). If the service is unreachable the
client logs a warning and falls back to the same hard-coded table after a short
circuit-breaker delay, so a payment is never lost because a peripheral service
is down. Full details are in `docs/REST_API.md`.

---

## 4. Project layout

```
webapps2024/                    the Django project (its Python package name)
├── manage.py
├── webapps.db                  SQLite database (created by migrate)
├── requirements.txt
├── docs/
│   ├── REST_API.md             REST resource documentation
│   └── screenshots/            the pages captured from the running application
├── scripts/
│   └── make_dev_certificate.py self-signed certificate for local HTTPS
├── templates/                  base layout, auth pages, payment pages, admin pages, errors
├── static/                     app.css, app.js, vendored Bootstrap 5.3
├── webapps2024/                settings, root URLConf, WSGI/ASGI, security middleware,
│   │                           money helpers, error views
│   └── management/commands/runhttps.py
├── register/                   User, Account, registration/login/logout, admin decorator
├── payapp/                     Transaction, PaymentRequest, Notification, views, services
└── restapi/                    rates, conversion views, HTTP client
```

The public URLs live below the `/webapps2026` context path; the inner package is
still called `webapps2024`, which is why that directory name appears above.

Every application follows the Django MTV split the brief asks for: models in
`models.py`, presentation in `templates/`, business logic in `views.py` (with the
money movement isolated in `payapp/services.py`), routing in `urls.py`.

---

## 5. Data model

* **User** — custom Django user; `email` is unique and is the identifier used to
  address payments; `is_staff` marks administrators.
* **Account** — one per user (`OneToOneField`), currency fixed at registration,
  two-decimal balance with a database `CHECK (balance >= 0)` constraint.
* **Transaction** — immutable ledger row: sender, recipient, amount and currency
  of the debit, converted amount and currency of the credit, rate, note,
  reference, timestamp.
* **PaymentRequest** — requester, target, amount and currency, note, status
  (`PENDING`/`PAID`/`REJECTED`/`CANCELLED`), link to the settling transaction.
* **Notification** — per-user message with level, optional link and read flag.

The opening balance and the `admin1` administrator are created by data
migrations, so a fresh `python manage.py migrate` produces a working,
specification-compliant system with no manual steps.

---

## 6. Security

| Concern | How it is addressed |
|---|---|
| Authentication | Django `auth` with hashed passwords and password validators; registration, login and POST-only logout |
| Access control | `login_required` on every user page; `register.decorators.admin_required` on every administrator page (403 for signed-in non-staff, redirect for anonymous); every queryset is filtered by the signed-in user |
| HTTPS | `python manage.py runhttps` serves TLS 1.2+; with the HTTPS posture enabled, `SECURE_SSL_REDIRECT`, secure session/CSRF cookies, HSTS and `SECURE_PROXY_SSL_HEADER` are all set |
| CSRF | `CsrfViewMiddleware`, `{% csrf_token %}` in every form, POST-only state changes, `SameSite=Lax` cookies; a custom 403 page explains an expired token |
| XSS | Autoescaping everywhere, no `|safe`/`mark_safe` on user data, and a strict Content-Security-Policy (`script-src 'self'`, no inline scripts) |
| SQL injection | Django ORM only — no raw SQL, no string-built queries |
| Clickjacking | `X-Frame-Options: DENY` plus `frame-ancestors 'none'` in the CSP |
| Seeded administrator | `admin1/admin1` exists after a fresh `migrate`, as the brief requires; a public deployment replaces that password with `ADMIN_PASSWORD` (see `start.sh`) |
| Session hardening | HttpOnly session cookie, rotating session key on login, eight-hour lifetime |
| Defence in depth | `nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `X-Permitted-Cross-Domain-Policies: none` |

`WEBAPPS_HTTPS=1` (or `manage.py runhttps`) switches the application into its
HTTPS-only posture. It stays off for plain `runserver` so that development and
automated tests do not redirect to a TLS port that is not listening.

---

## 7. Tests

```bash
python manage.py test
```

104 tests cover the models, the payment services (atomicity, locking, exact
money arithmetic, cross-currency settlement, insufficient funds), both forms and
every view, access control, the administrator pages, the REST resource, the
conversion client and the security headers.

```bash
python manage.py check --deploy   # deployment checks (HTTPS posture: run with WEBAPPS_HTTPS=1)
```

---

## 8. Configuration

All optional, read from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `DJANGO_SECRET_KEY` | development key | signing key |
| `DJANGO_DEBUG` | `1` | debug mode |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver,[::1]` | permitted hosts |
| `WEBAPPS_HTTPS` | `0` | enable the HTTPS-only posture |
| `CONVERSION_SERVICE_URL` | `http://127.0.0.1:8000/webapps2026` | base URL of the conversion service |
| `CONVERSION_SERVICE_TIMEOUT` | `3` | seconds before falling back to local rates |

