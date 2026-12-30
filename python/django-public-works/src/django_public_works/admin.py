from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import AmountKind, Place, Source, Work


class ReferenceAdmin(AuditedAdmin):
    """Labels can be edited; the identifiers other rows and programs rely on cannot."""

    identity = ["code"]

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*self.identity, *fields] if obj else fields


@admin.register(Source)
class SourceAdmin(ReferenceAdmin):
    list_display = ["code", "name", "nature", "publisher", "is_published"]
    list_filter = ["nature", "is_published"]
    search_fields = ["code", "name"]
    works = related_list_link("Works", "django_public_works.work", "source")


@admin.register(AmountKind)
class AmountKindAdmin(ReferenceAdmin):
    list_display = ["code", "name", "is_cost", "position"]
    search_fields = ["code", "name"]

    # Works refer to these codes from JSON, which the database cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Place)
class PlaceAdmin(ReferenceAdmin):
    identity = ["scheme", "code"]
    list_display = ["name", "scheme", "code", "level", "is_located"]
    list_filter = ["scheme", "level", ("latitude", admin.EmptyFieldListFilter)]
    search_fields = ["name", "code"]
    works = related_list_link("Works", "django_public_works.work", "place")

    @admin.display(description="on the map", boolean=True)
    def is_located(self, obj):
        return obj.latitude is not None


@admin.register(Work)
class WorkAdmin(VersionedAdmin):
    list_display = ["short_title", "place", "period", "costs", "program", "source", "state"]
    list_filter = [StateFilter, "source", "program"]
    list_select_related = ["place", "source"]
    search_fields = ["title", "title_search", "owner_name", "reference"]
    autocomplete_fields = ["source", "place"]
    ordering = ["-valid_from_earliest", "-pk"]
    show_full_result_count = False  # There can be many.
    revisions = ["correct", "retract"]

    @admin.display(description="title", ordering="title_search")
    def short_title(self, obj):
        return str(obj)

    @admin.display(description="amounts")
    def costs(self, obj):
        return ", ".join(
            f"{amount['kind']}: {amount['value']} {amount['currency']}" for amount in obj.amounts
        )
