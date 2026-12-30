"""The admin, and what its forms and the messages of Pymissive use."""

from devproject.urls import urlpatterns as development
from django.urls import include, path

urlpatterns = [
    path("accounts/", include("worldincontext.accounts.urls")),
    path("geoaddress/", include("django_geoaddress.urls")),
    path("missives/", include("django_pymissive.urls")),
    *development,
]
