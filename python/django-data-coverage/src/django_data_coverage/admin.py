from django.contrib import admin
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django_boosted import AdminBoostModel, admin_boost_link

from .models import CoverageGap, CoveragePolicy, CoverageRecord, Dataset, SourceRule, Stage

AUDIT = ["created_by", "created_at", "updated_by", "updated_at"]


@admin.register(Dataset)
class DatasetAdmin(AdminBoostModel):
    list_display = ["code", "name", "source", "computed_at"]
    search_fields = ["code", "name", "source"]

    def get_readonly_fields(self, request, obj=None):
        return [*(["code"] if obj else []), "computed_at", *AUDIT]

    @admin_boost_link(_("Coverage"), permission="django_data_coverage.view_coveragerecord")
    def coverage_link(self, request, obj):
        url = reverse(
            "admin:django_data_coverage_coveragerecord_changelist",
            current_app=self.admin_site.name,
        )
        return f"{url}?dataset__id__exact={obj.pk}"


@admin.register(CoveragePolicy)
class CoveragePolicyAdmin(AdminBoostModel):
    list_display = ["domain", "capability", "granularity", "accepts_partial", "accepts_stale"]
    list_filter = ["domain"]
    search_fields = ["domain", "capability"]
    readonly_fields = AUDIT


@admin.register(SourceRule)
class SourceRuleAdmin(AdminBoostModel):
    """Which source is believed first, for each type of data and subject."""

    list_display = [
        "dataset",
        "domain",
        "authority",
        "support",
        "position",
        "note",
        "subject",
    ]
    list_filter = ["domain", "authority", "support", "subject_kind"]
    list_select_related = ["dataset"]
    search_fields = ["dataset__code", "dataset__name", "subject_key", "note"]
    autocomplete_fields = ["dataset"]
    readonly_fields = AUDIT

    @admin.display(description=_("subject"), ordering="subject_key")
    def subject(self, obj):
        return f"{obj.subject_kind} {obj.subject_key}" if obj.subject_key else _("All")


@admin.register(CoverageRecord)
class CoverageRecordAdmin(AdminBoostModel):
    """Read-only: an edit would be lost at the next Dataset.replace_coverage()."""

    list_display = [
        "subject_key",
        "stage_label",
        "valid_from",
        "valid_to",
        "domain",
        "granularity",
        "is_complete",
        "expires_at",
        "audience",
        "dataset",
        "subject_kind",
    ]
    list_filter = ["stage", "is_complete", "domain", "subject_kind", "dataset"]
    list_select_related = ["dataset"]
    search_fields = ["subject_key"]

    _COLORS = {Stage.PUBLISHED: "success", Stage.VALIDATED: "info", Stage.INTEGRATED: "info"}

    @admin.display(description=_("stage"), ordering="stage")
    def stage_label(self, obj):
        return self.format_label(obj.get_stage_display(), self._COLORS.get(obj.stage, "default"))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CoverageGap)
class CoverageGapAdmin(AdminBoostModel):
    """What is left to find. Read-only: it is computed."""

    list_display = ["label", "domain", "valid_from", "valid_to", "subject_kind"]
    list_filter = ["domain", ("valid_to", admin.EmptyFieldListFilter), "subject_kind"]
    search_fields = ["label", "subject_key"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
