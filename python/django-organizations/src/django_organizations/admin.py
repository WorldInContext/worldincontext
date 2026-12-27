from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from . import models


@admin.register(models.Organization)
class OrganizationAdmin(AuditedAdmin):
    list_display = ["label", "id", "same_as"]
    list_select_related = ["same_as"]
    search_fields = ["label", "codes__code"]
    autocomplete_fields = ["same_as"]
    codes = related_list_link("Codes", "organizations.code", "organization", dropdown="Facts")
    lifespans = related_list_link(
        "Lifespan", "organizations.lifespan", "organization", dropdown="Facts"
    )
    statements = related_list_link(
        "Statements", "organizations.statement", "organization", dropdown="Facts"
    )
    sites = related_list_link("Sites", "organizations.site", "organization", dropdown="Facts")


@admin.register(models.CodeScheme, models.Property, models.SiteKind)
class ReferenceAdmin(AuditedAdmin):
    list_display = ["name", "key"]
    search_fields = ["name", "key"]


class FactAdmin(VersionedAdmin):
    list_display = ["organization", "__str__", "origin", "period", "state", "known_from"]
    list_filter = [StateFilter, "origin"]
    list_select_related = ["organization"]
    autocomplete_fields = ["organization"]
    search_fields = ["organization__label"]
    # Counting every row of a register takes longer than reading the page.
    show_full_result_count = False


@admin.register(models.Code)
class CodeAdmin(FactAdmin):
    list_filter = [*FactAdmin.list_filter, "scheme"]
    search_fields = ["organization__label", "code"]


@admin.register(models.Lifespan)
class LifespanAdmin(FactAdmin):
    pass


@admin.register(models.Statement)
class StatementAdmin(FactAdmin):
    list_filter = [*FactAdmin.list_filter, "property"]
    search_fields = ["organization__label", "value", "label"]


@admin.register(models.Site)
class SiteAdmin(FactAdmin):
    list_filter = [*FactAdmin.list_filter, "country"]
    search_fields = ["organization__label", "place"]


@admin.register(models.WantedOrganization)
class WantedOrganizationAdmin(AuditedAdmin):
    list_display = ["code", "scheme", "reason", "created_at"]
    list_filter = ["scheme"]
    search_fields = ["code", "reason"]
