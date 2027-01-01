from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ConfiguredConfig(AppConfig):
    name = "worldincontext.configured"
    label = "configured_sources"
    verbose_name = _("Configured sources")
    default_auto_field = "django.db.models.BigAutoField"
