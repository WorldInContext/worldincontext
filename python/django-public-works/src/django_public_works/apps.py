from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class PublicWorksConfig(AppConfig):
    name = "django_public_works"
    verbose_name = _("Public works")
    default_auto_field = "django.db.models.BigAutoField"
