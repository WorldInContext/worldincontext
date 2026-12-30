from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "worldincontext.accounts"

    def ready(self):
        """Close the form of the admin, which has neither limit on the attempts nor second factor.

        Here rather than in the URLs, because the admin keeps the form it had when they are read.
        """
        from allauth.account.decorators import secure_admin_login
        from django.contrib import admin

        admin.site.login = secure_admin_login(admin.site.login)
