from django.apps import AppConfig
from django.utils.translation import pgettext_lazy


class SearchConfig(AppConfig):
    name = "worldincontext.search"
    label = "search"
    verbose_name = pgettext_lazy("section", "Search")
    default_auto_field = "django.db.models.BigAutoField"
