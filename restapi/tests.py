from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import Client, TestCase, override_settings

from restapi import client, rates

CONVERSION_URL = "/webapps2026/conversion/{}/{}/{}/"
RATE_URL = "/webapps2026/conversion/{}/{}/"


class ConversionEndpointTests(TestCase):

    def test_gbp_to_usd_returns_exact_decimal_strings(self) -> None:
        response = self.client.get(CONVERSION_URL.format("GBP", "USD", "100"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/json"))
        self.assertEqual(
            response.json(),
            {
                "currency1": "GBP",
                "currency2": "USD",
                "rate": "1.27000000",
                "amount": "100.00",
                "converted_amount": "127.00",
            },
        )

    def test_same_currency_conversion_is_the_identity(self) -> None:
        response = self.client.get(CONVERSION_URL.format("GBP", "GBP", "100"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["rate"], "1.00000000")
        self.assertEqual(data["amount"], "100.00")
        self.assertEqual(data["converted_amount"], "100.00")

    def test_usd_to_gbp_uses_the_inverse_rate(self) -> None:
        response = self.client.get(CONVERSION_URL.format("USD", "GBP", "100"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["rate"], "0.78740157")
        self.assertEqual(data["converted_amount"], "78.74")

    def test_cross_rates_match_the_rate_table(self) -> None:
        for source, target in (
            ("EUR", "GBP"),
            ("GBP", "EUR"),
            ("USD", "EUR"),
            ("EUR", "USD"),
        ):
            with self.subTest(source=source, target=target):
                response = self.client.get(
                    CONVERSION_URL.format(source, target, "100")
                )
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual(data["currency1"], source)
                self.assertEqual(data["currency2"], target)
                self.assertEqual(
                    Decimal(data["rate"]), rates.get_rate(source, target)
                )
                self.assertEqual(
                    Decimal(data["converted_amount"]),
                    rates.convert(Decimal("100.00"), source, target),
                )

    def test_lowercase_currency_codes_are_accepted(self) -> None:
        response = self.client.get(CONVERSION_URL.format("gbp", "usd", "100"))

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["currency1"], "GBP")
        self.assertEqual(data["currency2"], "USD")
        self.assertEqual(data["rate"], "1.27000000")

    def test_unsupported_currency_returns_400_with_supported_list(self) -> None:
        response = self.client.get(CONVERSION_URL.format("XYZ", "USD", "100"))

        self.assertEqual(response.status_code, 400)
        self.assertTrue(response["Content-Type"].startswith("application/json"))
        data = response.json()
        self.assertIn("error", data)
        self.assertEqual(data["supported_currencies"], ["GBP", "USD", "EUR"])
        self.assertNotIn("converted_amount", data)

    def test_unsupported_currency_on_rate_endpoint_returns_400(self) -> None:
        response = self.client.get(RATE_URL.format("GBP", "XYZ"))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["supported_currencies"], ["GBP", "USD", "EUR"]
        )

    def test_invalid_amounts_are_rejected(self) -> None:
        for amount in ("abc", "0", "-5", "1.999", "999999999"):
            with self.subTest(amount=amount):
                response = self.client.get(
                    CONVERSION_URL.format("GBP", "USD", amount)
                )
                self.assertEqual(response.status_code, 400)
                data = response.json()
                self.assertIn("error", data)
                self.assertNotIn("converted_amount", data)


class ConversionRateEndpointTests(TestCase):

    def test_rate_endpoint_returns_the_rate_only(self) -> None:
        response = self.client.get(RATE_URL.format("GBP", "USD"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/json"))
        data = response.json()
        self.assertEqual(data["currency1"], "GBP")
        self.assertEqual(data["currency2"], "USD")
        self.assertEqual(data["rate"], "1.27000000")
        self.assertNotIn("amount", data)
        self.assertNotIn("converted_amount", data)


class MethodRestrictionTests(TestCase):

    def test_non_get_methods_return_json_405(self) -> None:
        url = CONVERSION_URL.format("GBP", "USD", "100")
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(url, data={})
                self.assertEqual(response.status_code, 405)
                self.assertTrue(
                    response["Content-Type"].startswith("application/json")
                )
                self.assertEqual(response.json(), {"error": "Only GET is allowed."})
                self.assertEqual(response["Allow"], "GET")

    def test_rate_endpoint_rejects_non_get_methods(self) -> None:
        response = self.client.post(RATE_URL.format("GBP", "USD"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["error"], "Only GET is allowed.")

    def test_post_returns_405_even_with_csrf_enforcement(self) -> None:
        client = Client(enforce_csrf_checks=True)

        response = client.post(CONVERSION_URL.format("GBP", "USD", "100"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["error"], "Only GET is allowed.")


class ClientFallbackTests(TestCase):

    def setUp(self) -> None:
        client.reset_circuit_breaker()

    @override_settings(CONVERSION_SERVICE_URL="")
    def test_client_falls_back_to_local_rates(self) -> None:
        converted = client.convert_currency(Decimal("100"), "GBP", "USD")

        self.assertEqual(converted, Decimal("127.00"))

    @override_settings(CONVERSION_SERVICE_URL="http://127.0.0.1:8000/webapps2026")
    def test_client_uses_the_http_service_when_it_is_available(self) -> None:
        response = mock.Mock(status_code=200)
        response.json.return_value = {
            "currency1": "GBP",
            "currency2": "USD",
            "rate": "1.27000000",
            "amount": "100.00",
            "converted_amount": "127.00",
        }

        with mock.patch("restapi.client.requests.get", return_value=response) as get:
            converted = client.convert_currency(Decimal("100"), "GBP", "USD")

        self.assertEqual(converted, Decimal("127.00"))
        get.assert_called_once()
        self.assertTrue(
            get.call_args.args[0].endswith("/conversion/GBP/USD/100.00/"),
            get.call_args,
        )


class SecurityHeaderTests(TestCase):

    def test_conversion_response_carries_the_security_headers(self) -> None:
        response = self.client.get(CONVERSION_URL.format("GBP", "USD", "100"))

        self.assertEqual(response.status_code, 200)

        self.assertIn("Content-Security-Policy", response)
        policy = response["Content-Security-Policy"]
        self.assertNotIn("unsafe-eval", policy)
        self.assertIn("script-src 'self'", policy)

        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
