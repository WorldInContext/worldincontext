from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin
from django.utils.translation import gettext_lazy as _
from django_temporal_core.admin import AuditedAdmin, VersionedAdmin, related_list_link

from . import models


@admin.register(models.Territory)
class TerritoryAdmin(AuditedAdmin):
    list_display = ["label", "id"]
    search_fields = ["label", "names__name", "codes__code"]
    names = related_list_link(
        _("Names"), "geography.territoryname", "territory", dropdown=_("Facts")
    )
    codes = related_list_link(
        _("Codes"), "geography.territorycode", "territory", dropdown=_("Facts")
    )
    types = related_list_link(
        _("Types"), "geography.typeassignment", "territory", dropdown=_("Facts")
    )
    shapes = related_list_link(
        _("Shapes"), "geography.geometryversion", "territory", dropdown=_("Facts")
    )
    emblems = related_list_link(
        _("Emblems"), "geography.territoryemblem", "territory", dropdown=_("Facts")
    )
    relations = related_list_link(
        _("Relations to others"), "geography.territoryrelation", "subject", dropdown=_("Facts")
    )
    inverse_relations = related_list_link(
        _("Relations from others"), "geography.territoryrelation", "object", dropdown=_("Facts")
    )


@admin.register(models.Perspective, models.CodeScheme, models.TerritoryType, models.RelationType)
class ReferenceAdmin(AuditedAdmin):
    list_display = ["name", "key"]
    search_fields = ["name", "key"]


class VersionAdmin(VersionedAdmin):
    list_display = ["__str__", "period", "state", "known_from", "known_to"]
    autocomplete_fields = ["territory"]
    search_fields = ["territory__label"]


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
class GeometryVersionAdmin(VersionAdmin, GISModelAdmin):  # type: ignore[misc]
    list_select_related = ["territory", "perspective"]

    def get_queryset(self, request):
        # Shapes can weigh megabytes and are not displayed.
        return super().get_queryset(request).defer("geometry")

    def get_exclude(self, request, obj=None):
        # A read-only geometry would be printed as raw coordinates.
        return ["geometry"] if obj else None


@admin.register(models.TerritoryEmblem)
class TerritoryEmblemAdmin(VersionAdmin):
    list_display = ["__str__", "kind", "is_unofficial", *VersionAdmin.list_display[1:]]
    list_filter = ["kind", "is_unofficial"]
    list_select_related = ["territory"]
    search_fields = ["territory__label", "image"]


@admin.register(models.EmblemImage)
class EmblemImageAdmin(AuditedAdmin):
    list_display = ["key", "license", "author"]
    list_filter = ["license"]
    search_fields = ["key", "author"]

    def get_queryset(self, request):
        return super().get_queryset(request).defer("content")

    def has_add_permission(self, request):
        return False  # A binary field has no form: images come from an import.


@admin.register(models.TerritoryRelation)
class TerritoryRelationAdmin(VersionAdmin):
    autocomplete_fields = ["subject", "object"]
    list_select_related = ["subject", "type", "object"]
    search_fields = ["subject__label", "object__label"]
