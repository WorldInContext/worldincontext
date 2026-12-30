"""What the settings add to django-allauth, which does the rest."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.internal.flows.login import get_authentication_records
from allauth.core.internal.ratelimit import get_ip
from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from django.contrib.auth import logout
from django.contrib.auth.backends import ModelBackend


class StaffBackend(ModelBackend):
    """Django only serves the admin: the other accounts sign in to the API, not here."""

    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and user.is_staff


class AccountAdapter(DefaultAccountAdapter):
    def _get_login_attempts_cache_key(self, request, **credentials):
        """Count the wrong passwords per account and address, as the API does.

        Per account alone, anybody could lock an administrator out.
        """
        key = super()._get_login_attempts_cache_key(request, **credentials)
        return f"{get_ip(request)}:{key}"


class SecondFactorMiddleware:
    """Ends the sessions opened without the code that the account asks for.

    Such as those that were already open when it was activated in the application.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and is_mfa_enabled(
            user, [Authenticator.Type.TOTP, Authenticator.Type.WEBAUTHN]
        ):
            records = get_authentication_records(request, user)
            if not any(record["method"] == "mfa" for record in records):
                logout(request)
        return self.get_response(request)
