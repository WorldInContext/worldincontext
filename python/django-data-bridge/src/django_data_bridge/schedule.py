"""Keep the data up to date: which pipelines are due, and how fresh each of them is.

Nothing runs by itself in an empty database. A pipeline is refreshed once it has succeeded, and
all of them once someone has asked to load everything.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import models
from django.db.models import Max
from django.utils import timezone

from .engine import hand_over, missing_settings, start
from .models import Batch, PipelineState, Run, RunProgress
from .pipelines import Pipeline, get_pipelines

_FIRST_RETRY = timedelta(hours=1)
_LAST_RETRY = timedelta(days=1)
#: Beyond this delay, a refresh that did not happen means that something is broken.
_LATE = timedelta(days=1)
#: A batch in which nothing moves for so long has lost its task.
_STALLED = timedelta(hours=1)


class Level(models.TextChoices):
    NEVER = "never", "never loaded"
    WAITING = "waiting", "waiting"
    RUNNING = "running", "running"
    FRESH = "fresh", "up to date"
    COPY = "copy", "from a copy"
    EMPTY = "empty", "loaded, but empty"
    LATE = "late", "late"
    FAILING = "failing", "failing"
    UNCONFIGURED = "unconfigured", "not configured"
    DISABLED = "disabled", "disabled"
    REMOVED = "removed", "no longer declared"


@dataclass(frozen=True)
class Freshness:
    level: Level
    #: When the next automatic refresh is due, possibly in the past. None if there is none.
    next_refresh: datetime | None


def freshness(state, pipeline: Pipeline | None, now=None) -> Freshness:
    """``state`` comes from ``PipelineState.objects.with_activity()``."""
    now = now or timezone.now()
    if pipeline is None:
        return Freshness(Level.REMOVED, None)
    if not state.is_enabled:
        return Freshness(Level.RUNNING if state.running else Level.DISABLED, None)
    if not state.running and missing_settings(pipeline):
        return Freshness(Level.UNCONFIGURED, None)
    due = _next_refresh(state, pipeline, now)
    if state.running:
        level = Level.RUNNING
    elif state.failures:
        level = Level.FAILING
    elif state.queued:
        level = Level.WAITING
    elif state.published_at is None:
        level = Level.NEVER
    elif due and due < now - _LATE:
        level = Level.LATE
    elif state.found == 0 and not pipeline.may_be_empty:
        level = Level.EMPTY
    elif state.copied_on:
        level = Level.COPY
    else:
        level = Level.FRESH
    return Freshness(level, due)


def interval(state, pipeline: Pipeline) -> timedelta | None:
    if state.refresh_days is None:
        return pipeline.refresh_every
    return timedelta(days=state.refresh_days) or None


def _next_refresh(state, pipeline, now):
    if state.refresh_days == 0 or not (state.published_at or state.is_automatic):
        return None
    if state.failures:
        # The exponent is bounded: a source can stay closed for years.
        wait = min(_FIRST_RETRY * 2 ** min(state.failures - 1, 10), _LAST_RETRY)
        return state.failed_at + wait
    if state.published_at is None:
        return now
    every = interval(state, pipeline)
    if state.copied_on:  # The source did not answer: ask it again soon.
        every = min(every or _LAST_RETRY, _LAST_RETRY)
    regular = state.published_at + every if every else None
    if state.signature != pipeline.signature():
        return min(now, regular) if regular else now
    return regular


def due_pipelines(now=None) -> list[str]:
    now = now or timezone.now()
    pipelines = get_pipelines()
    loaded, due = set(), {}
    for state in PipelineState.objects.with_activity().filter(code__in=pipelines):
        if state.published_at:
            loaded.add(state.code)
        when = freshness(state, pipelines[state.code], now).next_refresh
        if when and when <= now:
            due[state.code] = pipelines[state.code]
    # Those that need a source that cannot be loaded yet would be skipped: leave them out.
    while blocked := [c for c, one in due.items() if not set(one.needs) <= loaded | due.keys()]:
        for code in blocked:
            del due[code]
    return list(due)


def refresh(now=None) -> Batch | None:
    """Ask the task worker for what is due. Call it regularly: it does nothing otherwise."""
    now = now or timezone.now()
    _give_up_lost_runs(now)
    if Run.objects.pending().exists():
        _resume_stalled_batches(now)
        return None
    due = due_pipelines(now)
    return start(*due, reason=Batch.Reason.REFRESH) if due else None


def _give_up_lost_runs(now):
    """Fail the runs whose worker died, and go on with the rest of their batch."""
    pipelines = get_pipelines()
    for run in Run.objects.filter(status=Run.Status.RUNNING).select_related("pipeline", "batch"):
        limit = pipelines.get(run.pipeline.code, Pipeline).max_duration
        if run.started_at < now - limit:
            Run.objects.filter(pk=run.pk, status=Run.Status.RUNNING).update(
                status=Run.Status.FAILED,
                error=f"No news after {limit}: the worker probably stopped.",
                finished_at=now,
            )
            RunProgress.objects.filter(pk=run.pk).delete()
            if run.batch:
                hand_over(run.batch)


def _resume_stalled_batches(now):
    batches = Batch.objects.filter(runs__status=Run.Status.QUEUED).distinct()
    for batch in batches.exclude(runs__status=Run.Status.RUNNING):
        finished = batch.runs.aggregate(last=Max("finished_at"))["last"]
        if max(filter(None, [batch.updated_at, finished])) < now - _STALLED:
            batch.save()  # Dates this attempt, so that the next one waits as long.
            hand_over(batch)
