from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import (
    Dimension,
    DimensionValue,
    IndicatorDefinition,
    MethodVersion,
    Observation,
    ObservationStatus,
    Series,
    Source,
    Subject,
    Unit,
)


class ReferenceAdmin(AuditedAdmin):
    """Labels can be edited; the identifiers other rows and programs rely on cannot."""

    identity = ["code"]

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*self.identity, *fields] if obj else fields


class CodeAdmin(ReferenceAdmin):
    list_display = ["code", "name"]
    search_fields = ["code", "name"]


@admin.register(Unit)
class UnitAdmin(CodeAdmin):
    series = related_list_link("Series", "django_indicators.series", "unit")


@admin.register(Source)
class SourceAdmin(CodeAdmin):
    list_display = ["code", "name", "publisher"]
    series = related_list_link("Series", "django_indicators.series", "source")


@admin.register(IndicatorDefinition)
class IndicatorDefinitionAdmin(CodeAdmin):
    filter_horizontal = ["dimensions"]
    series = related_list_link("Series", "django_indicators.series", "indicator")


class UndeletableAdmin(ReferenceAdmin):
    # Series refer to these codes from JSON, which the database cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Dimension)
class DimensionAdmin(UndeletableAdmin):
    list_display = ["code", "name"]
    search_fields = ["code", "name"]
    values = related_list_link("Values", "django_indicators.dimensionvalue", "dimension")


@admin.register(DimensionValue)
class DimensionValueAdmin(UndeletableAdmin):
    identity = ["dimension", "code"]
    list_display = ["dimension", "code", "name"]
    list_filter = ["dimension"]


@admin.register(MethodVersion)
class MethodVersionAdmin(ReferenceAdmin):
    identity = ["code", "version"]
    list_display = ["code", "version"]
    search_fields = ["code", "version"]
    observations = related_list_link("Figures", "django_indicators.observation", "method")


@admin.register(Subject)
class SubjectAdmin(ReferenceAdmin):
    identity = ["kind", "key"]
    list_display = ["label", "kind", "key"]
    list_filter = ["kind"]
    search_fields = ["label", "key"]
    series = related_list_link("Series", "django_indicators.series", "subject")


@admin.register(Series)
class SeriesAdmin(AuditedAdmin):
    list_display = ["indicator", "subject", "dimensions", "population", "unit", "source"]
    list_filter = ["indicator", "source"]
    list_select_related = ["indicator", "subject", "unit", "source"]
    search_fields = ["indicator__name", "subject__label", "subject__key", "source__name"]
    autocomplete_fields = ["indicator", "subject", "unit", "source"]
    observations = related_list_link("Figures", "django_indicators.observation", "series")

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Observation)
class ObservationAdmin(VersionedAdmin):
    list_display = ["series", "period", "figure", "status_label", "state", "known_from", "known_to"]
    list_filter = [StateFilter, "status", "series__indicator"]
    list_select_related = ["series__indicator", "series__subject", "series__source"]
    autocomplete_fields = ["series", "method"]
    ordering = ["series", "valid_from_earliest", "-known_from"]
    revisions = ["correct", "retract"]  # Another period is another observation.

    @admin.display(description="value", ordering="value")
    def figure(self, obj):
        return "-" if obj.value is None else f"{obj.value:f}"  # With the published decimals.

    @admin.display(description="status", ordering="status")
    def status_label(self, obj):
        if obj.status == ObservationStatus.REPORTED:
            color = "success"
        else:
            color = "secondary" if obj.value is None else "warning"
        return self.format_label(obj.get_status_display(), color, size="small")
