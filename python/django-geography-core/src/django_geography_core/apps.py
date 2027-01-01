from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class GeographyCoreConfig(AppConfig):
    name = "django_geography_core"
    #: Prefix of the table names, which are part of the SQL contract.
    label = "geography"
    verbose_name = _("Geography")
    default_auto_field = "django.db.models.BigAutoField"
