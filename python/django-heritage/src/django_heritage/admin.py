from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Kind, Site, Source


class ReferenceAdmin(AuditedAdmin):
    """Labels can be edited; the code that other rows and programs rely on cannot."""

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return ["code", *fields] if obj else fields


@admin.register(Source)
class SourceAdmin(ReferenceAdmin):
    list_display = ["code", "name", "publisher", "is_published"]
    list_filter = ["is_published"]
    search_fields = ["code", "name"]
    sites = related_list_link("Sites", "django_heritage.site", "source")


@admin.register(Kind)
class KindAdmin(ReferenceAdmin):
    list_display = ["code", "name", "position"]
    search_fields = ["code", "name"]
    sites = related_list_link("Sites", "django_heritage.site", "kind")


@admin.register(Site)
class SiteAdmin(VersionedAdmin):
    list_display = ["name", "nature", "location", "period", "kind", "source", "state"]
    list_filter = [StateFilter, "kind", "starts_when", "source"]
    list_select_related = ["kind", "source"]
    search_fields = ["name", "location", "code"]
    autocomplete_fields = ["source", "kind"]
    ordering = ["-renown", "-pk"]
    revisions = ["correct", "retract"]
