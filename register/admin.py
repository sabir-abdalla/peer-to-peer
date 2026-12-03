"""
Django model administration entry points.

The service ships its own role-restricted administrator interface (see
``payapp.views.admin_*``) because the specification requires administrators to
register new administrators through application pages.  Django's built-in admin
site is deliberately not mounted: exposing two parallel administration
interfaces would widen the attack surface for no benefit.  Registering the
models here keeps the standard Django tooling (``django.contrib.admin`` could be
re-enabled in one line) working for maintenance.
"""

from __future__ import annotations

from django.contrib import admin

from .models import Account, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    """Read-only-ish listing used if the built-in admin is ever enabled."""

    list_display = ("username", "email", "first_name", "last_name", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name")
    list_filter = ("is_staff", "is_active")


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    """Account listing with the currency and current balance."""

    list_display = ("user", "currency", "balance", "created_at")
    list_filter = ("currency",)
    search_fields = ("user__username", "user__email")
    readonly_fields = ("created_at",)
