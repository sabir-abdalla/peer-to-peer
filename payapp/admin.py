"""
Django model administration entry points.

The application ships its own administrator pages (``payapp.views.admin_*``)
because the specification requires administrators to be created from within the
web application.  The registrations below keep the models manageable with the
standard Django tooling, should it be enabled.
"""

from __future__ import annotations

from django.contrib import admin

from .models import Notification, PaymentRequest, Transaction


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    """Read-only view of the payment ledger."""

    list_display = (
        "reference",
        "sender",
        "recipient",
        "amount",
        "currency",
        "converted_amount",
        "converted_currency",
        "created_at",
    )
    list_filter = ("currency", "converted_currency", "created_at")
    search_fields = ("reference", "sender__username", "recipient__username")
    readonly_fields = [field.name for field in Transaction._meta.fields]

    def has_add_permission(self, request) -> bool:  # noqa: D102 - admin hook
        return False

    def has_change_permission(self, request, obj=None) -> bool:  # noqa: D102
        return False


@admin.register(PaymentRequest)
class PaymentRequestAdmin(admin.ModelAdmin):
    """Payment requests, with their current status."""

    list_display = ("requester", "target", "amount", "currency", "status", "created_at")
    list_filter = ("status", "currency")
    search_fields = ("requester__username", "target__username")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    """Per-user notifications."""

    list_display = ("user", "message", "level", "is_read", "created_at")
    list_filter = ("level", "is_read")
    search_fields = ("user__username", "message")
