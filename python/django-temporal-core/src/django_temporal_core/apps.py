from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class TemporalCoreConfig(AppConfig):
    name = "django_temporal_core"
    verbose_name = _("Temporal core")
