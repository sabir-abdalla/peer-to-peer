# Peer-to-Peer

A multi-user payment service built with Django — a small, self-contained
PayPal: accounts in **GBP, USD or EUR**, instant transfers between registered
users, payment requests, notifications and an administrator console, with a REST
currency-conversion service behind the exchange rates.

**[Live demo](https://peer-to-peer-k9lp.onrender.com/webapps2026/)** · Django 5.2 · SQLite · Bootstrap 5

![Dashboard](docs/screenshots/02-dashboard.png)

## What it is

The project is a complete web application rather than a prototype: users
register, receive an opening balance of £1,000 (converted into the currency they
choose), and move money between each other by e-mail address. Every transfer is
recorded in a ledger and executed inside a single database transaction, so
balances, ledger rows and notifications can never disagree. Administrators get a
separate area to see every account and every payment, and to create further
administrators.

All money is pretend — no bank account, card or payment network is connected.

## What it does

- **Accounts** — register with a name, unique e-mail and a currency; the opening
  balance arrives converted at the fixed rates (GBP 1,000 · USD 1,270 · EUR 1,170).
- **Instant payments** — pay any registered e-mail address. The sender is debited
  and the recipient credited in their own currency, atomically, with the rate
  stored on the ledger row.
- **Payment requests** — ask someone for money; they can pay it or decline, and
  both parties are notified.
- **History and notifications** — payments sent, received, requested and answered,
  with balances, notes, references and per-user notifications.
- **Administration** — every account (searchable), every transaction and every
  request, plus creating new administrators.
- **Currency conversion REST service** — `GET /webapps2026/conversion/GBP/USD/100/`
  returns the rate and converted amount; the business logic calls it over HTTP.

<p align="center">
  <img src="docs/screenshots/03-send-money.png" width="49%" alt="Send money">
  <img src="docs/screenshots/04-transactions.png" width="49%" alt="Transaction history">
</p>

<p align="center">
  <img src="docs/screenshots/06-payment-request.png" width="49%" alt="Payment request">
  <img src="docs/screenshots/07-admin-overview.png" width="49%" alt="Administrator overview">
</p>

## Quick start

Requires Python 3.11+.

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python manage.py migrate        # creates webapps.db and the admin1 account
python manage.py seed_demo_data # optional: four demo users with a payment history
python manage.py runserver
```

Open **http://127.0.0.1:8000/webapps2026/** and sign in:

| Account | Password | Role |
|---|---|---|
| `admin1` | `admin1` | administrator |
| `alice` / `bob` / `carol` / `dave` | `PeerToPeer123` | users (GBP / USD / EUR / GBP) |

For HTTPS locally, generate a certificate once and use Django's TLS server:

```bash
python scripts/make_dev_certificate.py
python manage.py runhttps        # https://127.0.0.1:8443/webapps2026/
```

## Project layout

```
webapps2024/          Django project (settings, URLs, middleware, money helpers)
├── templates/        one base layout, auth, payment, request, admin and error pages
├── static/           stylesheet, vendored Bootstrap 5.3
├── register/         User, Account, registration/login/logout, access control
├── payapp/           Transaction, PaymentRequest, Notification, services, views
├── restapi/          conversion view, hard-coded rates, HTTP client
└── docs/             REST API reference, deployment guide, screenshots
```

Money movement lives in `payapp/services.py` (locking, conversion, ledger,
notifications), so the views stay thin and every path that changes a balance is
transactional.

## Tests and checks

```bash
python manage.py test          # 120 tests: payments, access control, security, REST
python manage.py check
```

## Deployment

`render.yaml`, `build.sh` and `start.sh` deploy the app to Render in one click
(gunicorn + WhiteNoise, HTTPS, migrated database, demo data seeded). Railway,
Fly.io and PythonAnywhere are covered in **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**;
the conversion resource is documented in **[docs/REST_API.md](docs/REST_API.md)**.
