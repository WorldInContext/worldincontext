from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class WordingConfig(AppConfig):
    name = "worldincontext.wording"
    label = "wording"
    verbose_name = _("Translations of the names")
    default_auto_field = "django.db.models.BigAutoField"
