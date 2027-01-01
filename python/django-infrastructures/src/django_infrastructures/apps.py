from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class InfrastructuresConfig(AppConfig):
    name = "django_infrastructures"
    verbose_name = _("Infrastructures")
    default_auto_field = "django.db.models.BigAutoField"
