from django import forms
from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin
from django.core.exceptions import ValidationError

from . import models


@admin.register(models.Territory)
class TerritoryAdmin(admin.ModelAdmin):
    list_display = ["label", "id"]
    search_fields = ["label", "names__name", "codes__code"]


@admin.register(models.Perspective, models.CodeScheme, models.TerritoryType, models.RelationType)
class ReferenceAdmin(admin.ModelAdmin):
    list_display = ["name", "key"]
    search_fields = ["name", "key"]


class VersionForm(forms.ModelForm):
    def validate_constraints(self):
        if self.errors:
            return
        # Django skips constraints involving fields absent from the form, here known_from and
        # known_to, so a conflict between versions would end in a server error.
        try:
            self.instance.validate_constraints()
        except ValidationError as error:
            self.add_error(None, error)


class VersionAdmin(admin.ModelAdmin):
    """Versions can be added and read; revising them needs correct(), change() or retract()."""

    form = VersionForm
    list_filter = [("known_to", admin.EmptyFieldListFilter)]
    autocomplete_fields = ["territory"]
    search_fields = ["territory__label"]
    period = ["valid_possible", "valid_certain", "known_from", "known_to"]

    def get_list_display(self, request):
        return ["__str__", *self.period]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.TerritoryName)
class TerritoryNameAdmin(VersionAdmin):
    search_fields = ["territory__label", "name"]


@admin.register(models.TerritoryCode)
class TerritoryCodeAdmin(VersionAdmin):
    search_fields = ["territory__label", "code"]


@admin.register(models.TypeAssignment)
class TypeAssignmentAdmin(VersionAdmin):
    list_select_related = ["territory", "type"]


@admin.register(models.GeometryVersion)
class GeometryVersionAdmin(VersionAdmin, GISModelAdmin):
    list_select_related = ["territory", "perspective"]

    def get_queryset(self, request):
        # Shapes can weigh megabytes and are not displayed.
        return super().get_queryset(request).defer("geometry")

    def get_exclude(self, request, obj=None):
        # A read-only geometry would be printed as raw coordinates.
        return ["geometry"] if obj else None


@admin.register(models.TerritoryRelation)
class TerritoryRelationAdmin(VersionAdmin):
    autocomplete_fields = ["subject", "object"]
    list_select_related = ["subject", "type", "object"]
    search_fields = ["subject__label", "object__label"]
