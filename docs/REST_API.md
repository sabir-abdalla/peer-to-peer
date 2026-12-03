# Currency-conversion REST service

The payment service ships a small, read-only REST service that converts money
between the three supported currencies.  The business logic layer calls it over
HTTP (`restapi/client.py`), as the coursework specification requires, and it can
also be used directly with `curl` or a browser.

Everything is mounted below the project's context path, `/webapps2026`.

## Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/webapps2026/conversion/{currency1}/{currency2}/{amount}/` | Convert `amount` of `currency1` into `currency2` |
| `GET` | `/webapps2026/conversion/{currency1}/{currency2}/` | Return the exchange rate only |

Only `GET` is accepted.  `POST`, `PUT`, `PATCH`, `DELETE`, … return `405` with a
JSON body.

### Parameters

| Name | In | Description |
|------|----|-------------|
| `currency1` | path | Source currency: `GBP`, `USD` or `EUR` (case-insensitive) |
| `currency2` | path | Target currency: `GBP`, `USD` or `EUR` (case-insensitive) |
| `amount` | path | Amount of `currency1`: a positive decimal with at most two decimal places, at most `1000000.00` |

Currency codes are echoed back in canonical upper case, so `gbp` is reported as
`GBP`.

### Exchange rates

The rates are hard-coded, as the specification demands.  They are expressed per
GB Pound and every cross rate is derived from that table:

| From | To | Rate |
|------|----|------|
| GBP | USD | `1.27000000` |
| GBP | EUR | `1.17000000` |
| USD | GBP | `0.78740157` |
| EUR | GBP | `0.85470085` |
| USD | EUR | `0.92125984` |
| EUR | USD | `1.08547009` |

The rate for a currency against itself is `1.00000000`.

## Responses

All successful and error bodies are JSON (`Content-Type: application/json`).
Amounts and rates are **strings containing exact decimals** – never JSON
numbers – so no binary floating-point error can ever appear in the response.

### `200 OK` – conversion

```json
{
  "currency1": "GBP",
  "currency2": "USD",
  "rate": "1.27000000",
  "amount": "100.00",
  "converted_amount": "127.00"
}
```

`amount` is rounded to two decimal places and `converted_amount` is rounded to
the nearest penny (commercial rounding).  `rate` always has eight decimal
places.

### `200 OK` – rate only

```json
{
  "currency1": "GBP",
  "currency2": "USD",
  "rate": "1.27000000"
}
```

There is no `amount` or `converted_amount` key on this resource.

### `400 Bad Request` – unsupported currency

Returned when `currency1` or `currency2` is not one of the supported currencies:

```json
{
  "error": "Unsupported currency: XYZ.",
  "supported_currencies": ["GBP", "USD", "EUR"]
}
```

### `400 Bad Request` – invalid amount

Returned when `amount` is not a number, is zero or negative, has more than two
decimal places, or is larger than `1000000.00`:

```json
{"error": "Use at most two decimal places."}
```

The message is one of:

| Input | `error` |
|-------|---------|
| `abc`, `NaN`, `Infinity` | `Enter a valid amount.` |
| `0`, `-5` | `The amount must be greater than zero.` |
| `1.999` | `Use at most two decimal places.` |
| `999999999` | `The amount is too large.` |

### `405 Method Not Allowed` – wrong HTTP method

Any method other than `GET` returns:

```json
{"error": "Only GET is allowed."}
```

with an `Allow: GET` response header.

## Examples

Run the plain-HTTP development server (port 8000):

```console
python manage.py runserver 8000
```

Then, with `curl` (on Windows use `curl.exe`):

```console
curl.exe http://127.0.0.1:8000/webapps2026/conversion/GBP/USD/100/
```

```json
{"currency1": "GBP", "currency2": "USD", "rate": "1.27000000",
 "amount": "100.00", "converted_amount": "127.00"}
```

Rate only:

```console
curl.exe http://127.0.0.1:8000/webapps2026/conversion/gbp/usd/
```

```json
{"currency1": "GBP", "currency2": "USD", "rate": "1.27000000"}
```

Reverse conversion (100 US dollars in GB Pounds):

```console
curl.exe http://127.0.0.1:8000/webapps2026/conversion/USD/GBP/100/
```

```json
{"currency1": "USD", "currency2": "GBP", "rate": "0.78740157",
 "amount": "100.00", "converted_amount": "78.74"}
```

Show the status line and headers (useful to see `400`/`405` responses):

```console
curl.exe -i http://127.0.0.1:8000/webapps2026/conversion/XYZ/USD/100/
```

```console
curl.exe -i -X POST http://127.0.0.1:8000/webapps2026/conversion/GBP/USD/100/
```

### Over HTTPS

The application is served over TLS with `python manage.py runhttps`; the
development certificate is self-signed, so `curl` needs `-k` (or
`--cacert certs/dev-cert.pem` once you trust it):

```console
python scripts/make_dev_certificate.py
python manage.py runhttps 127.0.0.1:8443
curl.exe -k https://127.0.0.1:8443/webapps2026/conversion/GBP/USD/100/
```

Plain HTTP requests to the TLS port are refused during the TLS handshake, and
the HTTPS deployment redirects any request that arrives marked as plain HTTP
(`X-Forwarded-Proto: http`) with `301` to the `https://` URL
(`SECURE_SSL_REDIRECT = True`).

## Client used by the business logic

`restapi/client.py` is the only interface the payment views use:

* `client.get_rate(source, target)` → `Decimal`;
* `client.convert_currency(amount, source, target)` → `Decimal`.

The client performs a real HTTP `GET` against `CONVERSION_SERVICE_URL`
(`http://127.0.0.1:8000/webapps2026` by default).  If the service is down, times
out or returns a malformed body it logs a warning and falls back to the same
hard-coded rate table (`restapi/rates.py`), so a payment is never lost because a
peripheral service is unavailable.

## Security notes

* `GET` only, so the resource cannot change state; a CSRF token is not needed
  and `405` responses are JSON even for `POST`.
* Responses carry the application-wide `Content-Security-Policy`,
  `X-Frame-Options: DENY` and `X-Content-Type-Options: nosniff` headers.
* No CORS headers are sent: the service is intended for same-origin use.
* The service validates its input against fixed currency codes and uses
  `Decimal` arithmetic throughout; no user input reaches the database.
