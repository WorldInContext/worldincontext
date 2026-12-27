from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import OuterRef, Subquery
from django.http import HttpResponseRedirect
from django.urls import reverse
from django_boosted import AdminBoostModel, admin_boost_link, admin_boost_view

from .engine import start
from .models import Issue, PipelineState, Run, Snapshot
from .pipelines import get_pipelines

_COLORS = {
    Run.Status.QUEUED: "secondary",
    Run.Status.RUNNING: "info",
    Run.Status.SUCCEEDED: "success",
    Run.Status.FAILED: "danger",
}
_RUN = "django_data_bridge.run_pipeline"


class ReadOnlyAdmin(AdminBoostModel):
    """Only the engine writes these rows."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def _list_url(self, model, **filters):
        name = f"admin:django_data_bridge_{model}_changelist"
        return reverse(name, current_app=self.admin_site.name, query=filters)

    def _status(self, value):
        return self.format_label(Run.Status(value).label, _COLORS[value], size="small")


@admin.register(PipelineState)
class PipelineAdmin(ReadOnlyAdmin):
    list_display = ["name", "code", "last_status", "published_at", "license"]
    actions = ["run_selected"]

    def get_queryset(self, request):
        last = Run.objects.filter(pipeline=OuterRef("pk")).order_by("-id")
        return super().get_queryset(request).annotate(last=Subquery(last.values("status")[:1]))

    @admin.display(description="last run")
    def last_status(self, obj):
        return self._status(obj.last) if obj.last else "-"

    @admin.display(description="license")
    def license(self, obj):
        pipeline = get_pipelines().get(obj.code)
        return pipeline.provider.describe().license if pipeline and pipeline.provider else "-"

    def has_run_permission(self, request):
        return request.user.has_perm(_RUN)

    @admin.action(description="Run the selected pipelines", permissions=["run"])
    def run_selected(self, request, queryset):
        self._start(request, queryset)

    def _start(self, request, states, **options):
        known = get_pipelines()
        for state in states:
            if state.code not in known:
                messages.error(request, f"{state} is no longer in DATA_BRIDGE_PIPELINES.")
                continue
            start(state.code, **options)
            messages.success(request, f"{state}: import requested. Follow it in its runs.")

    @admin_boost_view("confirm", "Run", requires_object=True, permission=_RUN)
    def run_view(self, request, obj, confirmed=False):
        if not self.has_run_permission(request):
            raise PermissionDenied
        if not confirmed:
            return {
                "confirm": f"Import “{obj}” now? It runs in the background and only records "
                "what changed.",
                "choices": ["Run", "Cancel"],
            }
        self._start(request, [obj])
        return HttpResponseRedirect(self._list_url("run", pipeline__id__exact=obj.pk))

    @admin_boost_view(
        "confirm",
        "Run and allow withdrawals",
        requires_object=True,
        permission=_RUN,
        dropdown=True,
    )
    def run_allowing_withdrawals_view(self, request, obj, confirmed=False):
        if not self.has_run_permission(request):
            raise PermissionDenied
        if not confirmed:
            return {
                "confirm": f"Import “{obj}”, even if the source lost much of its content? "
                "What it no longer contains will be withdrawn.",
                "choices": ["Run", "Cancel"],
                "confirm_class": "danger",
            }
        self._start(request, [obj], allow_withdrawals=True)
        return HttpResponseRedirect(self._list_url("run", pipeline__id__exact=obj.pk))

    @admin_boost_link("Runs", permission="django_data_bridge.view_run")
    def runs_link(self, request, obj):
        return self._list_url("run", pipeline__id__exact=obj.pk)


@admin.register(Run)
class RunAdmin(ReadOnlyAdmin):
    list_display = [
        "__str__",
        "status_label",
        "step",
        "created",
        "updated",
        "withdrawn",
        "unchanged",
        "set_aside",
        "started_at",
        "finished_at",
    ]
    list_filter = ["status", "pipeline"]
    list_select_related = ["pipeline"]

    @admin.display(description="status", ordering="status")
    def status_label(self, obj):
        return self._status(obj.status)

    @admin_boost_link("Issues", permission="django_data_bridge.view_issue")
    def issues_link(self, request, obj):
        return self._list_url("issue", run__id__exact=obj.pk) if obj.set_aside else None


@admin.register(Issue)
class IssueAdmin(ReadOnlyAdmin):
    list_display = ["key", "reason", "run"]
    list_filter = ["run__pipeline"]
    list_select_related = ["run__pipeline"]
    search_fields = ["key", "reason"]

    def lookup_allowed(self, lookup, value, request=None):
        return lookup == "run__id__exact" or super().lookup_allowed(lookup, value, request)


@admin.register(Snapshot)
class SnapshotAdmin(ReadOnlyAdmin):
    list_display = ["provider", "version", "license", "publisher", "size", "created_at"]
    list_filter = ["provider"]
