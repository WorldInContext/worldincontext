import functools

from django.apps import AppConfig


class MailConfig(AppConfig):
    name = "worldincontext.mail"

    def ready(self):
        """Offer the provider next to those of Pymissive.

        Pymissive only looks for providers in its own folder: this can go once it has one for SMTP.
        """
        from django_providerkit import api

        from .smtp import SmtpProvider

        merge = api.merge_api_providers

        @functools.wraps(merge)
        def merge_with_smtp(providers, package_name, model=None):
            providers = merge(providers, package_name, model=model)
            if package_name == "pymissive" and SmtpProvider.name not in {p.name for p in providers}:
                providers.append(SmtpProvider())
            return providers

        api.merge_api_providers = merge_with_smtp
