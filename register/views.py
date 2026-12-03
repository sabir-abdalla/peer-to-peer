"""
Authentication views: registration, login and logout.

These three views are the boundary between an anonymous visitor and the signed
in application, so the security decisions are spelled out here:

* Only :func:`register` and :class:`UserLoginView` are reachable without a
  session.  Every other page in the project is protected by ``login_required``
  or by :func:`register.decorators.admin_required`.
* Passwords never reach this module in clear text: the registration form hashes
  them, and login goes through ``django.contrib.auth.authenticate`` (via
  ``LoginView``), which also applies the configured password validators when a
  password is changed.
* All state-changing requests are POST requests protected by Django's
  ``CsrfViewMiddleware`` (installed in ``MIDDLEWARE``) and every form template
  renders ``{% csrf_token %}``.  Logout is POST-only, so a link or image on a
  third-party page cannot sign a user out (logout CSRF).
* The ``next`` parameter accepted by ``LoginView`` is validated with
  ``url_has_allowed_host_and_scheme`` before it is followed, so login cannot be
  used as an open redirect.
* Messages are rendered by the templates with autoescaping; nothing here marks
  user-supplied text as safe.
"""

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
    """
    Create an account, sign the new user in and show the dashboard.

    The view is intentionally public: it is the only way to obtain an account.
    It is nevertheless safe because

    * a visitor who is already signed in is redirected to the dashboard instead
      of being shown a second registration form, and
    * the POST is validated by :class:`~register.forms.RegistrationForm`, which
      enforces the required names, a unique e-mail address, Django's password
      validators and the currency choice.

    On success the new user is logged in with ``django.contrib.auth.login`` and
    a flash message states the opening balance *in the account's own currency*,
    which is converted from the GBP baseline by :mod:`register.signals`.
    Invalid submissions are re-rendered with their field errors; the form is
    never silently discarded and no partial user is created (the account is
    created by a signal inside the same request).
    """
    if request.user.is_authenticated:
        # Signing in again is pointless and could overwrite the session.
        return redirect("payapp:dashboard")

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            # ``login`` needs the user's backend; with the single configured
            # ModelBackend Django resolves it automatically.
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
    """
    Sign in an existing user with a username and password.

    ``redirect_authenticated_user`` prevents a signed-in visitor from being
    asked to log in again (and from accidentally switching accounts).  The
    ``next`` parameter is accepted automatically and is validated by Django's
    ``url_has_allowed_host_and_scheme`` check before the redirect, so a crafted
    link cannot bounce the user to an external site.  Failed attempts return the
    form with a generic error message that does not reveal whether the username
    exists, which avoids account enumeration.
    """

    template_name = "register/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class UserLogoutView(LogoutView):
    """
    End the current session.

    Django 5 only accepts POST here (``LogoutView.http_method_names``), which is
    deliberate: a GET logout could be triggered by an ``<img>`` tag on another
    site.  The success page is the login form, and a short flash message tells
    the user that the session really ended.
    """

    next_page = "register:login"

    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Log out, then leave a friendly confirmation for the login page."""
        response = super().post(request, *args, **kwargs)
        # The message is added after ``auth_logout`` flushed the session; the
        # messages framework stores it in the response cookies instead, so it
        # survives the flush and is shown on the login page.
        messages.info(request, "You have been signed out.")
        return response
