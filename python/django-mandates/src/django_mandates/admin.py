from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import IdentifierScheme, Office, Person, PersonCode, Role, Source, Term


class ReferenceAdmin(AuditedAdmin):
    """Labels can be edited; the identifiers other rows and programs rely on cannot."""

    identity = ["key"]
    list_display = ["key", "name"]
    search_fields = ["key", "name"]

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*self.identity, *fields] if obj else fields


@admin.register(Role)
class RoleAdmin(ReferenceAdmin):
    list_display = ["key", "name", "position"]
    offices = related_list_link("Offices", "django_mandates.office", "role")


@admin.register(IdentifierScheme)
class IdentifierSchemeAdmin(ReferenceAdmin):
    pass


@admin.register(Source)
class SourceAdmin(ReferenceAdmin):
    identity = ["code"]
    list_display = ["code", "name", "publisher"]
    search_fields = ["code", "name"]
    terms = related_list_link("Terms", "django_mandates.term", "source")


@admin.register(Person)
class PersonAdmin(AuditedAdmin):
    list_display = ["name", "same_as"]
    list_select_related = ["same_as"]
    search_fields = ["name", "codes__code"]
    autocomplete_fields = ["same_as"]
    terms = related_list_link("Terms", "django_mandates.term", "person")
    codes = related_list_link("Identifiers", "django_mandates.personcode", "person")


@admin.register(PersonCode)
class PersonCodeAdmin(AuditedAdmin):
    list_display = ["person", "scheme", "code"]
    list_filter = ["scheme"]
    list_select_related = ["person", "scheme"]
    search_fields = ["person__name", "code"]
    autocomplete_fields = ["person"]


@admin.register(Office)
class OfficeAdmin(ReferenceAdmin):
    identity = ["role", "subject_kind", "subject_key", "code"]
    list_display = ["__str__", "role", "subject_kind", "subject_key", "is_shared"]
    list_filter = ["role", "subject_kind", "is_shared"]
    list_select_related = ["role"]
    search_fields = ["name", "subject_key"]
    terms = related_list_link("Terms", "django_mandates.term", "office")


@admin.register(Term)
class TermAdmin(VersionedAdmin):
    list_display = ["person", "office", "title", "period", "source", "state", "known_from"]
    list_filter = [StateFilter, "office__role", "source"]
    list_select_related = ["person", "office__role", "source"]
    autocomplete_fields = ["person", "office", "source"]
    search_fields = ["person__name", "office__name", "title"]
    ordering = ["office", "-valid_from_earliest", "-known_from"]
    revisions = ["correct", "retract"]  # Another term is another record.
