from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from webapps2024.money import format_money

from .forms import LoginForm, RegistrationForm

logger = logging.getLogger(__name__)


def register(request: HttpRequest) -> HttpResponse:

    if request.user.is_authenticated:
        return redirect("payapp:dashboard")

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(
                request,
                f"Welcome, {user.full_name}. Your account is ready with an "
                f"opening balance of {format_money(user.balance, user.currency)}.",
            )
            logger.info(
                "Registered new %s account for user %s",
                user.currency,
                user.username,
            )
            return redirect("payapp:dashboard")
    else:
        form = RegistrationForm()

    return render(request, "register/register.html", {"form": form})


class UserLoginView(LoginView):

    template_name = "register/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class UserLogoutView(LogoutView):

    next_page = "register:login"

    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Log out, then leave a friendly confirmation for the login page."""
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been signed out.")
        return response
