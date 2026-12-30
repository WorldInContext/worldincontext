from devproject.urls import urlpatterns as development
from django.apps import apps
from django.urls import include, path

urlpatterns = [
    path("internal/", include("django_rust_bridge.urls")),
    *development,
]
if apps.is_installed("django_pymissive"):  # it needs them to send
    urlpatterns.append(path("missives/", include("django_pymissive.urls")))
