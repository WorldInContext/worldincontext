from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from django_temporal_core.admin import (
    ReferenceAdmin,
    StateFilter,
    VersionedAdmin,
)

from .models import AmountKind, Work


@admin.register(AmountKind)
class AmountKindAdmin(ReferenceAdmin):
    list_display = ["code", "name", "is_cost", "position"]
    search_fields = ["code", "name"]

    # Works refer to these codes from JSON, which the database cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Work)
class WorkAdmin(VersionedAdmin):
    list_display = ["short_title", "place", "period", "costs", "program", "source", "state"]
    list_filter = [StateFilter, "nature", "source", "program"]
    list_select_related = ["place", "source"]
    search_fields = ["title", "title_search", "owner_name", "reference"]
    autocomplete_fields = ["source", "place"]
    ordering = ["-valid_from_earliest", "-pk"]
    show_full_result_count = False  # There can be many.
    revisions = ["correct", "retract"]

    @admin.display(description=_("title"), ordering="title_search")
    def short_title(self, obj):
        return str(obj)

    @admin.display(description=_("amounts"))
    def costs(self, obj):
        return ", ".join(
            f"{amount['kind']}: {amount['value']} {amount['currency']}" for amount in obj.amounts
        )
