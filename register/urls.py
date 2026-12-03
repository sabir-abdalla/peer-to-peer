"""URL routes for registration, login and logout.

All routes are mounted below ``/webapps2026/`` by the root URLConf, which
satisfies the required context path.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "register"

urlpatterns = [
    # Create an account (username, names, email, password, currency).
    path("register/", views.register, name="register"),
    # Log in.
    path("login/", views.UserLoginView.as_view(), name="login"),
    # Log out (POST only - a GET link would allow logout CSRF).
    path("logout/", views.UserLogoutView.as_view(), name="logout"),
]
