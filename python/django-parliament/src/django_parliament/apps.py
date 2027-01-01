from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ParliamentConfig(AppConfig):
    name = "django_parliament"
    verbose_name = _("Parliaments")
    default_auto_field = "django.db.models.BigAutoField"
