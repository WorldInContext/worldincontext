from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from django_temporal_core.admin import (
    ReferenceAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Category, Event


@admin.register(Category)
class CategoryAdmin(ReferenceAdmin):
    list_display = ["code", "name", "position"]
    search_fields = ["code", "name"]
    events = related_list_link(_("Events"), "django_events.event", "category")


@admin.register(Event)
class EventAdmin(VersionedAdmin):
    list_display = ["title", "location", "period", "toll", "category", "source", "state"]
    list_filter = [StateFilter, "category", "source"]
    list_select_related = ["category", "source"]
    search_fields = ["title", "location", "code"]
    autocomplete_fields = ["source", "category"]
    ordering = ["-valid_from_earliest", "-pk"]
    revisions = ["correct", "retract"]

    @admin.display(description=_("deaths"), ordering="deaths")
    def toll(self, obj):
        return f"< {obj.deaths_below}" if obj.deaths_below is not None else obj.deaths
