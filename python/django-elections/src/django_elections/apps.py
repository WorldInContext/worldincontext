from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ElectionsConfig(AppConfig):
    name = "django_elections"
    verbose_name = _("Elections")
    default_auto_field = "django.db.models.BigAutoField"
