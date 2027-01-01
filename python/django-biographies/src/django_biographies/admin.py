from django.contrib import admin
from django_temporal_core.admin import ReferenceAdmin, StateFilter, VersionedAdmin

from .models import Creation, Domain, Person, Step


@admin.register(Domain)
class DomainAdmin(ReferenceAdmin):
    list_display = ["code", "name", "position"]
    search_fields = ["code", "name"]


@admin.register(Person)
class PersonAdmin(VersionedAdmin):
    list_display = ["name", "description", "born", "died", "source", "state"]
    list_filter = [StateFilter, "source"]
    list_select_related = ["source"]
    search_fields = ["name", "description", "code"]
    autocomplete_fields = ["source"]
    ordering = ["-renown", "-pk"]
    revisions = ["correct", "retract"]


@admin.register(Step)
class StepAdmin(VersionedAdmin):
    list_display = ["person", "kind", "title", "location", "period", "source", "state"]
    list_filter = [StateFilter, "kind", "source"]
    list_select_related = ["source"]
    search_fields = ["person", "title", "location"]
    autocomplete_fields = ["source"]
    ordering = ["person", "-pk"]
    revisions = ["correct", "retract"]


@admin.register(Creation)
class CreationAdmin(VersionedAdmin):
    list_display = ["name", "description", "domain", "made", "location", "source", "state"]
    list_filter = [StateFilter, "domain", "source"]
    list_select_related = ["source"]
    search_fields = ["name", "description", "code"]
    autocomplete_fields = ["source"]
    ordering = ["-renown", "-pk"]
    revisions = ["correct", "retract"]
