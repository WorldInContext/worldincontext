from django.contrib import admin

from .models import (
    Dimension,
    DimensionValue,
    IndicatorDefinition,
    MethodVersion,
    Observation,
    Series,
    Source,
    Subject,
    Unit,
)


class ReferenceAdmin(admin.ModelAdmin):
    """Labels can be edited; the identifiers other rows and programs rely on cannot."""

    identity = ["code"]

    def get_readonly_fields(self, request, obj=None):
        return self.identity if obj else []


@admin.register(Unit, Source)
class CodeAdmin(ReferenceAdmin):
    list_display = ["code", "name"]
    search_fields = ["code", "name"]


@admin.register(IndicatorDefinition)
class IndicatorDefinitionAdmin(CodeAdmin):
    filter_horizontal = ["dimensions"]


class UndeletableAdmin(ReferenceAdmin):
    # Series refer to these codes from JSON, which PostgreSQL cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Dimension)
class DimensionAdmin(UndeletableAdmin):
    list_display = ["code", "name"]
    search_fields = ["code", "name"]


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


@admin.register(Subject)
class SubjectAdmin(ReferenceAdmin):
    identity = ["kind", "key"]
    list_display = ["label", "kind", "key"]
    list_filter = ["kind"]
    search_fields = ["label", "key"]


@admin.register(Series)
class SeriesAdmin(admin.ModelAdmin):
    list_display = ["indicator", "subject", "dimensions", "population", "unit", "source"]
    list_filter = ["indicator", "source"]
    list_select_related = ["indicator", "subject", "unit", "source"]
    search_fields = ["indicator__name", "subject__label", "subject__key", "source__name"]
    autocomplete_fields = ["indicator", "subject", "unit", "source"]

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Observation)
class ObservationAdmin(admin.ModelAdmin):
    """Figures can be added and read; revising them needs correct() or retract()."""

    list_display = ["series", "valid_possible", "value", "status", "known_from", "known_to"]
    list_filter = ["status", "series__indicator", ("known_to", admin.EmptyFieldListFilter)]
    list_select_related = ["series__indicator", "series__subject", "series__source"]
    autocomplete_fields = ["series", "method"]
    ordering = ["series", "valid_from_earliest", "-known_from"]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
