from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import Affiliation, Choice, Election, Result, Source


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
    elections = related_list_link("Elections", "django_elections.election", "source")


@admin.register(Affiliation)
class AffiliationAdmin(ReferenceAdmin):
    identity = ["scheme", "code"]
    list_display = ["name", "scheme", "code", "color"]
    list_filter = ["scheme"]
    search_fields = ["name", "code"]


@admin.register(Election)
class ElectionAdmin(ReferenceAdmin):
    list_display = ["name", "round", "held_on", "kind", "source"]
    list_filter = ["kind", "source"]
    list_select_related = ["source"]
    search_fields = ["name", "code", "question"]
    autocomplete_fields = ["source"]
    date_hierarchy = "held_on"
    choices = related_list_link("Choices", "django_elections.choice", "election")
    results = related_list_link("Results", "django_elections.result", "election")


@admin.register(Choice)
class ChoiceAdmin(ReferenceAdmin):
    identity = ["election", "code"]
    list_display = ["name", "election", "affiliation"]
    list_filter = ["election__kind"]
    list_select_related = ["election", "affiliation"]
    search_fields = ["name", "code", "election__name"]
    autocomplete_fields = ["election", "affiliation"]

    # Results refer to these codes from JSON, which the database cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Result)
class ResultAdmin(VersionedAdmin):
    list_display = ["label", "election", "registered", "voters", "expressed", "leader", "state"]
    list_filter = [StateFilter, "election__kind"]
    list_select_related = ["election"]
    search_fields = ["label", "place_key", "election__name"]
    autocomplete_fields = ["election"]
    ordering = ["-valid_from_earliest", "-pk"]
    show_full_result_count = False  # There can be many.
    revisions = ["correct", "retract"]

    @admin.display(description="first")
    def leader(self, obj):
        return f"{obj.votes[0]['choice']}: {obj.votes[0]['votes']}" if obj.votes else ""
