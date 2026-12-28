from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Category, Event, Place, Source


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
    events = related_list_link("Events", "django_events.event", "source")


@admin.register(Category)
class CategoryAdmin(ReferenceAdmin):
    list_display = ["code", "name", "position"]
    search_fields = ["code", "name"]
    events = related_list_link("Events", "django_events.event", "category")


@admin.register(Place)
class PlaceAdmin(ReferenceAdmin):
    identity = ["scheme", "code"]
    list_display = ["name", "scheme", "code", "area_km2", "is_located"]
    list_filter = ["scheme", ("latitude", admin.EmptyFieldListFilter)]
    search_fields = ["name", "code"]

    # Events refer to places from JSON, which the database cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="on the map", boolean=True)
    def is_located(self, obj):
        return obj.latitude is not None


@admin.register(Event)
class EventAdmin(VersionedAdmin):
    list_display = ["title", "location", "period", "toll", "category", "source", "state"]
    list_filter = [StateFilter, "category", "source"]
    list_select_related = ["category", "source"]
    search_fields = ["title", "location", "code"]
    autocomplete_fields = ["source", "category"]
    ordering = ["-valid_from_earliest", "-pk"]
    revisions = ["correct", "retract"]

    @admin.display(description="deaths", ordering="deaths")
    def toll(self, obj):
        return f"< {obj.deaths_below}" if obj.deaths_below is not None else obj.deaths
