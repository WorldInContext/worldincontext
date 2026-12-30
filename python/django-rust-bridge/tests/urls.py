from devproject.urls import urlpatterns as development
from django.urls import include, path

urlpatterns = [
    path("internal/", include("django_rust_bridge.urls")),
    path("missives/", include("django_pymissive.urls")),  # Pymissive needs them to send
    *development,
]
