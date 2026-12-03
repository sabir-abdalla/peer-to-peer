"""
Root URL configuration for the Peer-to-Peer payment service.

Every user-facing route is served from the context path configured in
``CONTEXT_PATH`` (``/webapps2026``), so the prefix appears in exactly one place
in the project.  The application level URLConf modules are:

``register.urls``
    Authentication: registration, login and logout.
``payapp.urls``
    The authenticated application: dashboard, payments, payment requests,
    transaction history and the administrator area.
``restapi.urls``
    The currency-conversion REST service used by the business logic layer.

The bare site root redirects to the application so that a visitor typing
``http://127.0.0.1:8000/`` lands in the right place.
"""

from django.conf import settings
from django.urls import include, path
from django.views.generic import RedirectView

#: URL prefix without its leading slash, as ``path()`` expects it.
_PREFIX = f"{settings.CONTEXT_PATH.strip('/')}/"

urlpatterns = [
    path(
        "",
        RedirectView.as_view(url=f"{settings.CONTEXT_PATH}/", permanent=False),
        name="site-root",
    ),
    path(_PREFIX, include("register.urls")),
    path(_PREFIX, include("payapp.urls")),
    path(_PREFIX, include("restapi.urls")),
]

# Custom error handlers (templates live in templates/).
handler403 = "webapps2024.views.permission_denied"
handler404 = "webapps2024.views.page_not_found"
handler500 = "webapps2024.views.server_error"
