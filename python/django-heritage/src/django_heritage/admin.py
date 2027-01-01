from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from django_temporal_core.admin import (
    ReferenceAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Kind, Site


@admin.register(Kind)
class KindAdmin(ReferenceAdmin):
    list_display = ["code", "name", "position"]
    search_fields = ["code", "name"]
    sites = related_list_link(_("Sites"), "django_heritage.site", "kind")


@admin.register(Site)
class SiteAdmin(VersionedAdmin):
    list_display = ["name", "nature", "location", "period", "kind", "source", "state"]
    list_filter = [StateFilter, "kind", "starts_when", "source"]
    list_select_related = ["kind", "source"]
    search_fields = ["name", "location", "code"]
    autocomplete_fields = ["source", "kind"]
    ordering = ["-renown", "-pk"]
    revisions = ["correct", "retract"]
