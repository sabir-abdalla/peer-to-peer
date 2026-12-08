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
