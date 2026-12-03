"""URL routes for the authenticated application.

Everything is mounted below ``/webapps2026/``.  Route names are used by
templates (``{% url 'payapp:pay' %}``), so they form part of the interface
contract between the views and the presentation layer.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "payapp"

urlpatterns = [
    # User area -----------------------------------------------------------------
    path("", views.dashboard, name="dashboard"),
    path("pay/", views.make_payment, name="pay"),
    path("request/", views.request_payment, name="request_payment"),
    path("transactions/", views.transactions, name="transactions"),
    path("notifications/", views.notifications, name="notifications"),
    path(
        "notifications/read/<int:pk>/",
        views.notification_read,
        name="notification_read",
    ),
    path(
        "requests/<int:pk>/",
        views.request_respond,
        name="request_respond",
    ),
    # Administrator area --------------------------------------------------------
    path("admin/", views.admin_dashboard, name="admin_dashboard"),
    path("admin/users/", views.admin_users, name="admin_users"),
    path("admin/transactions/", views.admin_transactions, name="admin_transactions"),
    path("admin/register/", views.admin_register, name="admin_register"),
]
