from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class HeritageConfig(AppConfig):
    name = "django_heritage"
    verbose_name = _("Heritage")
    default_auto_field = "django.db.models.BigAutoField"
