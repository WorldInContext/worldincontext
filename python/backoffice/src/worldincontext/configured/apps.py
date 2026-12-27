from django.apps import AppConfig


class ConfiguredConfig(AppConfig):
    name = "worldincontext.configured"
    label = "configured_sources"
    verbose_name = "Configured sources"
    default_auto_field = "django.db.models.BigAutoField"
