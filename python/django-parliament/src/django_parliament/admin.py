from django.contrib import admin
from django_temporal_core.admin import (
    AuditedAdmin,
    ReferenceAdmin,
    StateFilter,
    VersionedAdmin,
    related_list_link,
)

from .models import (
    AgendaItem,
    Ballot,
    Chamber,
    Declaration,
    Group,
    GroupResult,
    Interest,
    Legislature,
    Participant,
    Sitting,
    Source,
    Speech,
    Text,
    TextStep,
    Vote,
)


class ReadOnlyAdmin(AuditedAdmin):
    """Rows that belong to another one, and are replaced with it."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Source)
class SourceAdmin(ReferenceAdmin):
    list_display = ["code", "name", "publisher", "license"]
    search_fields = ["code", "name"]
    ballots = related_list_link("Ballots", "django_parliament.ballot", "source")


@admin.register(Chamber)
class ChamberAdmin(ReferenceAdmin):
    list_display = ["code", "name", "layout", "place_kind", "place_key"]
    list_filter = ["layout"]
    search_fields = ["code", "name"]
    legislatures = related_list_link("Legislatures", "django_parliament.legislature", "chamber")
    sittings = related_list_link("Sittings", "django_parliament.sitting", "chamber")


@admin.register(Legislature)
class LegislatureAdmin(ReferenceAdmin):
    identity = ["chamber", "code"]
    list_display = ["name", "chamber", "starts_on", "ends_on"]
    list_filter = ["chamber"]
    list_select_related = ["chamber"]
    search_fields = ["code", "name"]
    groups = related_list_link("Groups", "django_parliament.group", "legislature")
    ballots = related_list_link("Ballots", "django_parliament.ballot", "legislature")


@admin.register(Group)
class GroupAdmin(ReferenceAdmin):
    identity = ["legislature", "code"]
    list_display = ["name", "short_name", "legislature", "starts_on", "ends_on"]
    list_filter = ["legislature"]
    list_select_related = ["legislature"]
    search_fields = ["code", "name", "short_name"]


@admin.register(Participant)
class ParticipantAdmin(ReferenceAdmin):
    identity = ["scheme", "code"]
    list_display = ["name", "scheme", "code"]
    list_filter = ["scheme"]
    search_fields = ["name", "code"]
    votes = related_list_link("Votes", "django_parliament.vote", "participant")
    speeches = related_list_link("Speeches", "django_parliament.speech", "participant")


@admin.register(Text)
class TextAdmin(ReferenceAdmin):
    identity = ["chamber", "code"]
    list_display = ["title", "kind", "status", "law_number", "opened_on", "chamber"]
    list_filter = ["chamber", "status"]
    list_select_related = ["chamber"]
    raw_id_fields = ["same_as"]
    search_fields = ["code", "title", "law_number"]
    steps = related_list_link("Steps", "django_parliament.textstep", "text")
    ballots = related_list_link("Ballots", "django_parliament.ballot", "text")


@admin.register(TextStep)
class TextStepAdmin(ReadOnlyAdmin):
    list_display = ["position", "happened_on", "kind", "title", "body", "text"]
    list_filter = ["kind"]
    list_select_related = ["text"]


@admin.register(Sitting)
class SittingAdmin(ReferenceAdmin):
    identity = ["chamber", "code"]
    list_display = ["title", "kind", "status", "starts_at", "chamber"]
    list_filter = ["chamber", "kind", "status"]
    list_select_related = ["chamber"]
    date_hierarchy = "starts_at"
    search_fields = ["code", "title"]
    agenda = related_list_link("Agenda", "django_parliament.agendaitem", "sitting")
    speeches = related_list_link("Debate", "django_parliament.speech", "sitting")
    ballots = related_list_link("Ballots", "django_parliament.ballot", "sitting")


@admin.register(AgendaItem)
class AgendaItemAdmin(ReadOnlyAdmin):
    list_display = ["position", "title", "sitting"]
    list_select_related = ["sitting"]


@admin.register(Speech)
class SpeechAdmin(ReadOnlyAdmin):
    list_display = ["position", "speaker", "heading", "sitting"]
    list_select_related = ["sitting"]
    search_fields = ["speaker", "heading"]
    show_full_result_count = False


@admin.register(Ballot)
class BallotAdmin(VersionedAdmin):
    list_display = ["number", "title", "period", "result", "votes_for", "votes_against", "state"]
    list_filter = [StateFilter, "legislature", "outcome"]
    ordering = ["-valid_from_earliest", "-number", "-known_from"]
    search_fields = ["title", "=number"]
    autocomplete_fields = ["legislature", "source", "sitting", "text"]
    revisions = ["retract"]  # A corrected ballot comes with its votes: only a source has them.
    groups = related_list_link("Groups", "django_parliament.groupresult", "ballot")
    votes = related_list_link("Votes", "django_parliament.vote", "ballot")

    _COLORS = {Ballot.Outcome.ADOPTED: "success", Ballot.Outcome.REJECTED: "danger"}

    @admin.display(description="result", ordering="outcome")
    def result(self, obj):
        color = self._COLORS.get(obj.outcome, "secondary")
        return self.format_label(obj.get_outcome_display(), color, size="small")


@admin.register(GroupResult)
class GroupResultAdmin(ReadOnlyAdmin):
    list_display = ["ballot", "group", "position", "votes_for", "votes_against", "abstentions"]
    list_select_related = ["ballot", "group"]
    show_full_result_count = False


@admin.register(Vote)
class VoteAdmin(ReadOnlyAdmin):
    list_display = ["ballot", "participant", "group", "position", "by_proxy", "intended"]
    list_filter = ["position", "by_proxy"]
    list_select_related = ["ballot", "participant", "group"]
    search_fields = ["participant__name"]
    show_full_result_count = False


@admin.register(Declaration)
class DeclarationAdmin(ReadOnlyAdmin):
    list_display = ["participant", "role", "filed_on", "published_on", "source"]
    list_filter = ["source"]
    list_select_related = ["participant", "source"]
    search_fields = ["participant__name", "code"]
    interests = related_list_link("Interests", "django_parliament.interest", "declaration")


@admin.register(Interest)
class InterestAdmin(ReadOnlyAdmin):
    list_display = ["organization", "activity", "kind", "starts", "ends", "declaration"]
    list_filter = ["kind"]
    list_select_related = ["declaration__participant"]
    search_fields = ["organization", "activity", "declaration__participant__name"]
    show_full_result_count = False
