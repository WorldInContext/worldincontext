from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Kind, Link, Party, Source


class ReferenceAdmin(AuditedAdmin):
    """Labels can be edited; the identifiers other rows and programs rely on cannot."""

    identity = ["code"]

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*self.identity, *fields] if obj else fields


@admin.register(Source)
class SourceAdmin(ReferenceAdmin):
    list_display = ["code", "name", "publisher", "is_published"]
    list_filter = ["is_published"]
    search_fields = ["code", "name"]
    links = related_list_link("Links", "django_links.link", "source")


@admin.register(Kind)
class KindAdmin(ReferenceAdmin):
    # Another unit would change the meaning of the values already recorded.
    identity = ["code", "unit"]
    list_display = ["code", "name", "reverse_name", "theme", "unit", "position"]
    search_fields = ["code", "name", "reverse_name"]
    links = related_list_link("Links", "django_links.link", "kind")


@admin.register(Party)
class PartyAdmin(ReferenceAdmin):
    identity = ["kind", "key"]
    list_display = ["label", "kind", "key"]
    list_filter = ["kind"]
    search_fields = ["label", "key"]
    links_out = related_list_link("Links from it", "django_links.link", "origin")
    links_in = related_list_link("Links to it", "django_links.link", "destination")


@admin.register(Link)
class LinkAdmin(VersionedAdmin):
    list_display = ["origin", "kind", "destination", "value", "period", "title", "source", "state"]
    list_filter = [StateFilter, "kind", "source"]
    list_select_related = ["origin", "destination", "kind", "source"]
    search_fields = ["origin__label", "destination__label", "title", "code"]
    autocomplete_fields = ["source", "kind", "origin", "destination"]
    ordering = ["-pk"]
    show_full_result_count = False  # There can be a million of them.
    revisions = ["correct", "retract"]
