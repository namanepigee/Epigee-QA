from django.urls import include, path, re_path

from api.errors import route_not_found

urlpatterns = [
    path("api/", include("api.urls")),
    re_path(r"^.*$", route_not_found),  # every unknown route -> 404 ROUTE_NOT_FOUND (also with DEBUG on)
]
handler404 = route_not_found
