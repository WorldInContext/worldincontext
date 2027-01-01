from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BiographiesConfig(AppConfig):
    name = "django_biographies"
    verbose_name = _("Biographies")
    default_auto_field = "django.db.models.BigAutoField"
