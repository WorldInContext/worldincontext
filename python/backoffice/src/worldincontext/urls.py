"""The admin, and the search of addresses that its forms use."""

from devproject.urls import urlpatterns as development
from django.urls import include, path

urlpatterns = [
    path("geoaddress/", include("django_geoaddress.urls")),
    *development,
]
