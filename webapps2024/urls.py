from django.conf import settings
from django.urls import include, path
from django.views.generic import RedirectView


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


handler403 = "webapps2024.views.permission_denied"
handler404 = "webapps2024.views.page_not_found"
handler500 = "webapps2024.views.server_error"
