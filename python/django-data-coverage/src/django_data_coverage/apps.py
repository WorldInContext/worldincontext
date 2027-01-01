from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class DataCoverageConfig(AppConfig):
    name = "django_data_coverage"
    verbose_name = _("Data coverage")
    default_auto_field = "django.db.models.BigAutoField"
