from django.apps import AppConfig


class GeographyCoreConfig(AppConfig):
    name = "django_geography_core"
    #: Prefix of the table names, which are part of the SQL contract.
    label = "geography"
    verbose_name = "Geography"
    default_auto_field = "django.db.models.BigAutoField"
