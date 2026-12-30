from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Category, Infrastructure, Kind, Source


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
    links = related_list_link("Infrastructures", "django_infrastructures.infrastructure", "source")


@admin.register(Kind)
class KindAdmin(ReferenceAdmin):
    # Another form or unit would change the meaning of what is already recorded.
    identity = ["code", "is_line", "unit"]
    list_display = ["code", "name", "is_line", "unit", "position"]
    search_fields = ["code", "name"]


@admin.register(Category)
class CategoryAdmin(ReferenceAdmin):
    identity = ["kind", "code"]
    list_display = ["code", "name", "kind", "position"]
    list_filter = ["kind"]
    search_fields = ["code", "name"]
    links = related_list_link(
        "Infrastructures", "django_infrastructures.infrastructure", "category"
    )


@admin.register(Infrastructure)
class InfrastructureAdmin(VersionedAdmin):
    list_display = ["__str__", "category", "size", "place", "period", "source", "state"]
    list_filter = [StateFilter, "category", "source"]
    list_select_related = ["category__kind", "source"]
    search_fields = ["name", "code", "place"]
    autocomplete_fields = ["source", "category"]
    ordering = ["-pk"]
    show_full_result_count = False  # There are a hundred thousand of them.
    revisions = ["correct", "retract"]
