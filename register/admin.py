from __future__ import annotations

from django.contrib import admin

from .models import Account, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):


    list_display = ("username", "email", "first_name", "last_name", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name")
    list_filter = ("is_staff", "is_active")


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):

    list_display = ("user", "currency", "balance", "created_at")
    list_filter = ("currency",)
    search_fields = ("user__username", "user__email")
    readonly_fields = ("created_at",)
