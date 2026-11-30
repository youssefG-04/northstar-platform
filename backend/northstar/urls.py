from django.urls import include, path

from .api import api

urlpatterns = [
    path("api/v1/", api.urls),
    # Authentication flows for the single-page apps: allauth headless (ADR-0013), browser client only.
    path("_allauth/", include("allauth.headless.urls")),
]
