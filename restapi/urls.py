"""
URL routes for the currency-conversion REST service.

The exported resource is called ``conversion`` and lives directly below the
context path, giving

``/webapps2026/conversion/{currency1}/{currency2}/{amount}/``
    Convert ``amount`` of ``currency1`` into ``currency2``.

``/webapps2026/conversion/{currency1}/{currency2}/``
    Return the exchange rate between the two currencies.

Only ``GET`` is allowed; any other method is rejected with ``405``.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "restapi"

urlpatterns = [
    path(
        "conversion/<str:currency1>/<str:currency2>/<str:amount>/",
        views.conversion,
        name="conversion",
    ),
    path(
        "conversion/<str:currency1>/<str:currency2>/",
        views.conversion_rate,
        name="conversion_rate",
    ),
]
