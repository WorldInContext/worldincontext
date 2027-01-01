from collections import defaultdict

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from django_boosted import AdminBoostModel, admin_boost_link, admin_boost_view

from .copies import copy_form
from .engine import enabled_codes, missing_settings, start, start_everything
from .models import Batch, Issue, PipelineState, Run, Snapshot
from .pipelines import get_pipelines
from .progress import get_progress
from .schedule import Level, find_retries, freshness, interval, retry

_COLORS = {
    Run.Status.QUEUED: "secondary",
    Run.Status.RUNNING: "info",
    Run.Status.SUCCEEDED: "success",
    Run.Status.FAILED: "danger",
    Run.Status.SKIPPED: "secondary",
}
_FRESHNESS_COLORS = {
    Level.NEVER: "secondary",
    Level.WAITING: "secondary",
    Level.RUNNING: "info",
    Level.FRESH: "success",
    Level.COPY: "warning",
    Level.EMPTY: "warning",
    Level.LATE: "warning",
    Level.FAILING: "danger",
    Level.UNCONFIGURED: "secondary",
    Level.DISABLED: "secondary",
    Level.REMOVED: "secondary",
}
#: The reasons given by ``find_retries()``.
_RETRIES = {"failed": _("Failed"), "skipped": _("Skipped"), "empty": _("Empty")}
_RUN = "django_data_bridge.run_pipeline"


def _declared(state):
    """The pipeline of a row, looked up once for all its columns."""
    if not hasattr(state, "declared"):
        state.declared = get_pipelines().get(state.code)
    return state.declared


def _progress_url(model_admin, batch):
    name = "admin:django_data_bridge_batch_progress_view"
    return reverse(name, args=[batch.pk], current_app=model_admin.admin_site.name)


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
    """The sources and how fresh they are. Only the switch and the rhythm can be changed."""

    list_display = [
        "name",
        "freshness_label",
        "last_update",
        "copied_on",
        "next_refresh",
        "rhythm",
        "license",
        "code",
    ]
    list_filter = ["is_enabled"]
    actions = ["run_selected", "enable_selected", "disable_selected"]
    fields = [
        "name",
        "code",
        "freshness_label",
        "last_update",
        "copied_on",
        "next_refresh",
        "is_enabled",
        "rhythm",
        "refresh_days",
        "license",
    ]
    readonly_fields = [name for name in fields if name not in ("is_enabled", "refresh_days")]

    def has_change_permission(self, request, obj=None):
        return AdminBoostModel.has_change_permission(self, request, obj)

    def get_queryset(self, request):
        return super().get_queryset(request).with_activity()

    @admin.display(description=_("state"))
    def freshness_label(self, obj):
        level = freshness(obj, _declared(obj)).level
        label = Run.Cause(obj.cause).label if level == Level.FAILING and obj.cause else level.label
        return self.format_label(label, _FRESHNESS_COLORS[level], size="small")

    @admin.display(description=_("last update"), ordering="published_at")
    def last_update(self, obj):
        return obj.published_at

    @admin.display(description=_("next refresh"))
    def next_refresh(self, obj):
        if obj.running or obj.queued:
            return "-"
        when = freshness(obj, _declared(obj)).next_refresh
        if when is None:
            return "-"
        return when if when > timezone.now() else _("as soon as possible")

    @admin.display(description=_("refresh"))
    def rhythm(self, obj):
        pipeline = _declared(obj)
        if pipeline is None or not obj.is_enabled or obj.refresh_days == 0:
            return _("stopped")
        if every := interval(obj, pipeline):
            if every.days == 1:
                return _("every day")
            return _("every %(days)s days") % {"days": every.days}
        return _("fixed edition") if pipeline.provider else _("after its sources")

    @admin.display(description=_("license"))
    def license(self, obj):
        pipeline = _declared(obj)
        return pipeline.provider.describe().license if pipeline and pipeline.provider else "-"

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET":
            self._warn(request)
        return super().changelist_view(request, extra_context)

    def _warn(self, request):
        """Say at the top of the list what needs attention."""
        pipelines = get_pipelines()
        names, failing, unset = defaultdict(list), defaultdict(list), set()
        for state in PipelineState.objects.with_activity():
            pipeline = pipelines.get(state.code)
            level = freshness(state, pipeline).level
            names[level].append(state.name)
            if level == Level.FAILING:
                failing[state.cause].append(state.name)
            if level == Level.UNCONFIGURED:
                unset.update(missing_settings(pipeline))
        if failing[""]:
            messages.error(
                request,
                _(
                    "The last import failed: %(pipelines)s. The last valid data is still in "
                    "place. The reason is in the runs."
                )
                % {"pipelines": ", ".join(failing[""])},
            )
        if failing[Run.Cause.REFUSED]:
            messages.error(
                request,
                _(
                    "The source refuses to answer us: %(pipelines)s. Waiting is rarely enough: "
                    "check its conditions, or add a copy."
                )
                % {"pipelines": ", ".join(failing[Run.Cause.REFUSED])},
            )
        if failing[Run.Cause.UNAVAILABLE]:
            messages.warning(
                request,
                _("The source is unavailable: %(pipelines)s. It is asked again by itself.")
                % {"pipelines": ", ".join(failing[Run.Cause.UNAVAILABLE])},
            )
        if names[Level.UNCONFIGURED]:
            messages.info(
                request,
                _("Not configured: %(pipelines)s. Set %(settings)s.")
                % {
                    "pipelines": ", ".join(names[Level.UNCONFIGURED]),
                    "settings": ", ".join(sorted(unset)),
                },
            )
        if names[Level.EMPTY]:
            messages.warning(
                request,
                _(
                    "Loaded, but without any data: %(pipelines)s. Check the source, or what the "
                    "import depends on."
                )
                % {"pipelines": ", ".join(names[Level.EMPTY])},
            )
        if names[Level.COPY]:
            messages.warning(
                request,
                _(
                    "The source could not be reached: %(pipelines)s. The data comes from a copy. "
                    "The source is asked again every day."
                )
                % {"pipelines": ", ".join(names[Level.COPY])},
            )
        if names[Level.LATE]:
            messages.warning(
                request,
                _(
                    "Late: %(pipelines)s. Check that refresh_pipelines and the task worker are "
                    "running."
                )
                % {"pipelines": ", ".join(names[Level.LATE])},
            )
        ignored = len(names[Level.UNCONFIGURED]) + len(names[Level.DISABLED])
        if len(names[Level.NEVER]) == sum(map(len, names.values())) - ignored:
            messages.info(request, _("There is no data yet: start with “Load everything”."))
        if pending := len(names[Level.RUNNING]) + len(names[Level.WAITING]):
            messages.info(
                request, _("Imports in progress: %(pending)s left.") % {"pending": pending}
            )

    def has_run_permission(self, request):
        return request.user.has_perm(_RUN)

    @admin.action(description=_("Run the selected pipelines"), permissions=["run"])
    def run_selected(self, request, queryset):
        return self._start(request, queryset)

    @admin.action(description=_("Enable the selected pipelines"), permissions=["change"])
    def enable_selected(self, request, queryset):
        self._switch(request, queryset, True)

    @admin.action(description=_("Disable the selected pipelines"), permissions=["change"])
    def disable_selected(self, request, queryset):
        self._switch(request, queryset, False)

    def _switch(self, request, queryset, is_enabled):
        states = list(PipelineState.objects.filter(pk__in=queryset.values("pk")))
        for state in states:
            state.is_enabled = is_enabled
            state.save(update_fields=["is_enabled", "updated_at"])
        count = len(states)
        if is_enabled:
            text = ngettext("%(count)d pipeline enabled.", "%(count)d pipelines enabled.", count)
        else:
            text = ngettext(
                "%(count)d pipeline disabled: its data stays.",
                "%(count)d pipelines disabled: their data stays.",
                count,
            )
        messages.success(request, text % {"count": count})

    def _start(self, request, states, **options):
        known = get_pipelines()
        codes = []
        for state in states:
            if state.code in known and not state.is_enabled:
                messages.warning(request, _("%(state)s is disabled.") % {"state": state})
            elif state.code in known:
                codes.append(state.code)
            else:
                messages.error(
                    request,
                    _("%(state)s is no longer in DATA_BRIDGE_PIPELINES.") % {"state": state},
                )
        if not codes:
            return HttpResponseRedirect(self._list_url("pipelinestate"))
        batch = start(*codes, **options)
        messages.success(request, _("Import requested. Follow it here."))
        return self._follow(request, batch)

    def _follow(self, request, batch):
        if request.user.has_perm("django_data_bridge.view_batch"):
            return HttpResponseRedirect(_progress_url(self, batch))
        return HttpResponseRedirect(self._list_url("run", batch__id__exact=batch.pk))

    @admin_boost_view("confirm", _("Load everything"), requires_object=False, permission=_RUN)
    def load_everything_view(self, request, confirmed=False):
        if not self.has_run_permission(request):
            raise PermissionDenied
        if not confirmed:
            return {
                "confirm": _(
                    "Import the %(count)s enabled pipelines now, in the right order? It runs in "
                    "the background and only records what changed. From then on, each source is "
                    "refreshed at its own rhythm."
                )
                % {"count": len(enabled_codes())},
                "choices": [_("Load everything"), _("Cancel")],
            }
        batch = start_everything()
        if batch is None:
            messages.warning(request, _("Imports are already in progress: wait for their end."))
            return HttpResponseRedirect(self._list_url("run"))
        messages.success(request, _("Everything is being loaded, one source after the other."))
        return self._follow(request, batch)

    @admin_boost_view("confirm", _("Retry failed imports"), requires_object=False, permission=_RUN)
    def retry_view(self, request, confirmed=False):
        if not self.has_run_permission(request):
            raise PermissionDenied
        if Run.objects.pending().exists():
            messages.warning(request, _("Imports are already in progress: wait for their end."))
            return HttpResponseRedirect(self._list_url("run"))
        found = find_retries()
        if not found:
            messages.info(request, _("There is nothing to retry."))
            return HttpResponseRedirect(self._list_url("pipelinestate"))
        if not confirmed:
            names = [
                f"{_RETRIES[reason]}: {', '.join(map(str, some))}."
                for reason, some in found.items()
            ]
            return {
                "confirm": _(
                    "Import again %(count)s pipelines that gave no data the last time? The others "
                    "are left alone, unless they depend on data that changes. %(names)s"
                )
                % {"count": sum(map(len, found.values())), "names": " ".join(names)},
                "choices": [_("Retry"), _("Cancel")],
            }
        batch = retry()
        if batch is None:  # Someone else was faster.
            messages.warning(request, _("Imports are already in progress: wait for their end."))
            return HttpResponseRedirect(self._list_url("run"))
        messages.success(request, _("Import requested. Follow it here."))
        return self._follow(request, batch)

    @admin_boost_view("confirm", _("Run"), requires_object=True, permission=_RUN)
    def run_view(self, request, obj, confirmed=False):
        if not self.has_run_permission(request):
            raise PermissionDenied
        if not confirmed:
            return {
                "confirm": _(
                    "Import “%(obj)s” now? It runs in the background and only records what changed."
                )
                % {"obj": obj},
                "choices": [_("Run"), _("Cancel")],
            }
        return self._start(request, [obj])

    @admin_boost_view(
        "confirm",
        _("Run and allow withdrawals"),
        requires_object=True,
        permission=_RUN,
        dropdown=True,
    )
    def run_allowing_withdrawals_view(self, request, obj, confirmed=False):
        if not self.has_run_permission(request):
            raise PermissionDenied
        if not confirmed:
            return {
                "confirm": _(
                    "Import “%(obj)s”, even if the source lost much of its content? What it no "
                    "longer contains will be withdrawn."
                )
                % {"obj": obj},
                "choices": [_("Run"), _("Cancel")],
                "confirm_class": "danger",
            }
        return self._start(request, [obj], allow_withdrawals=True)

    @admin_boost_view("adminform", _("Add a copy"), permission=_RUN, dropdown=True)
    def add_copy_view(self, request, obj, form=None):
        """For a source that cannot be reached from here, or that takes hours."""
        if not self.has_run_permission(request):
            raise PermissionDenied
        pipeline = _declared(obj)
        if pipeline is None or pipeline.provider is None:
            messages.error(request, _("“%(obj)s” does not read any file.") % {"obj": obj})
            return HttpResponseRedirect(self._list_url("pipelinestate"))
        if form is None:
            return {"form": copy_form(pipeline.provider)(), "has_file_field": True}
        if problem := form.keep():
            form.add_error("file", problem)
            return {"form": form, "has_file_field": True}
        messages.info(
            request, _("The copy is kept. It is only used if the source does not answer.")
        )
        return self._start(request, [obj])

    @admin_boost_link(_("Runs"), permission="django_data_bridge.view_run")
    def runs_link(self, request, obj):
        return self._list_url("run", pipeline__id__exact=obj.pk)


@admin.register(Batch)
class BatchAdmin(ReadOnlyAdmin):
    list_display = ["__str__", "created_at", "progress", "failed"]
    list_filter = ["reason"]

    def get_queryset(self, request):
        pending = Q(runs__status__in=[Run.Status.QUEUED, Run.Status.RUNNING])
        return (
            super()
            .get_queryset(request)
            .annotate(
                total=Count("runs"),
                done=Count("runs", filter=~pending),
                failed=Count("runs", filter=Q(runs__status=Run.Status.FAILED)),
            )
        )

    @admin.display(description=_("done"))
    def progress(self, obj):
        return _("%(done)s of %(total)s") % {"done": obj.done, "total": obj.total}

    @admin.display(description=_("failed"), ordering="failed")
    def failed(self, obj):
        return obj.failed

    @admin_boost_link(_("Runs"), permission="django_data_bridge.view_run")
    def runs_link(self, request, obj):
        return self._list_url("run", batch__id__exact=obj.pk)

    @admin_boost_view("message", _("Progress"), permission="view")
    def progress_view(self, request, obj):
        """Where the batch is, for as long as it takes. The page reloads itself."""
        progress = get_progress(obj)
        labels = [
            (
                Run.Status(name),
                self._status(name),
                count,
                self._list_url("run", batch__id__exact=obj.pk, status__exact=name),
            )
            for name, count in progress.counts.items()
            if count
        ]
        failures = obj.runs.filter(status=Run.Status.FAILED).select_related("pipeline")
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": str(obj),
            "progress": progress,
            "statuses": labels,
            "failures": failures.order_by("pk"),
            "changelist_url": self._list_url("batch"),
        }
        return TemplateResponse(request, "admin/django_data_bridge/batch/progress.html", context)


@admin.register(Run)
class RunAdmin(ReadOnlyAdmin):
    list_display = [
        "__str__",
        "status_label",
        "cause",
        "step",
        "created",
        "updated",
        "withdrawn",
        "unchanged",
        "set_aside",
        "copy_of",
        "started_at",
        "finished_at",
    ]
    list_filter = ["status", "cause", "pipeline"]
    list_select_related = ["pipeline", "snapshot"]

    def lookup_allowed(self, lookup, value, request=None):
        return lookup == "batch__id__exact" or super().lookup_allowed(lookup, value, request)

    @admin.display(description=_("status"), ordering="status")
    def status_label(self, obj):
        return self._status(obj.status)

    @admin.display(description=_("copy of"))
    def copy_of(self, obj):
        return obj.snapshot.day if obj.source_error and obj.snapshot else None

    @admin_boost_link(_("Issues"), permission="django_data_bridge.view_issue")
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
    list_display = [
        "provider",
        "version",
        "license",
        "publisher",
        "size",
        "copied_on",
        "created_at",
    ]
    list_filter = ["provider"]

    def has_delete_permission(self, request, obj=None):
        """Only a copy added by mistake, before a run uses it."""
        return (
            obj is not None
            and obj.copied_on is not None
            and not obj.runs.exists()
            and request.user.has_perm(_RUN)
        )

    def delete_model(self, request, obj):
        file = obj.file
        super().delete_model(request, obj)
        if file:
            file.delete(save=False)

    @admin_boost_view("adminform", _("Download"), permission="view")
    def download_view(self, request, obj):
        """To use the file in another installation, as a copy."""
        if not obj.has_file:
            messages.error(request, _("This file is no longer kept."))
            return HttpResponseRedirect(self._list_url("snapshot"))
        return FileResponse(obj.file.open("rb"), as_attachment=True)
