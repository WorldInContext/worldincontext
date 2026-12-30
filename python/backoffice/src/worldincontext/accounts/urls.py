"""Only what signing in to the admin needs: accounts are managed in the application."""

from allauth.account.views import login, logout
from allauth.mfa.base.views import authenticate
from django.urls import path

urlpatterns = [
    path("login/", login, name="account_login"),
    path("logout/", logout, name="account_logout"),
    path("code/", authenticate, name="mfa_authenticate"),
]
