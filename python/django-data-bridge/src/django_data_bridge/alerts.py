"""Tell someone about the sources that stay broken, without waiting for a visit to the admin.

This only decides when there is something to say, and what. The project writes the message and
sends it: ``DATA_BRIDGE_ALERTS`` names a function that takes a ``Report``.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.module_loading import import_string

from .engine import missing_settings
from .models import PipelineState, Run
from .pipelines import get_pipelines
from .schedule import Level, freshness

#: The least time between two messages, whatever happens in the meantime.
_PAUSE = timedelta(days=1)
#: When to say again what is still broken.
_REMINDER = timedelta(days=7)
_LONGEST_REASON = 300


@dataclass(frozen=True)
class Problem:
    state: PipelineState
    #: ``FAILING``, ``COPY`` (the source does not answer: a copy is used) or ``LATE`` (nothing even
    #: tried: the task worker has probably stopped).
    level: Level
    since: datetime
    #: The last attempt, or now if it is late.
    until: datetime
    is_new: bool

    @property
    def cause(self):
        """A ``Run.Cause``, or "" if it is not known."""
        return self.state.cause if self.level == Level.FAILING else ""

    @property
    def reason(self):
        """The start of the last error. Its addresses lose their query, which can hold a key."""
        field = {Level.FAILING: "error", Level.COPY: "source_error"}.get(self.level)
        if field is None:
            return ""
        runs = Run.objects.filter(pipeline=self.state.pk).exclude(**{field: ""})
        error = runs.order_by("-pk").values_list(field, flat=True).first() or ""
        text = " ".join(re.sub(r"\?[^\s'\")]+", "?…", error).split())
        return text if len(text) <= _LONGEST_REASON else f"{text[:_LONGEST_REASON]}…"


@dataclass(frozen=True)
class Report:
    #: All that is broken, the new problems first.
    problems: list[Problem]
    #: What an earlier message said was broken, and works again.
    recovered: list[PipelineState]


def send_alerts(now=None) -> Report | None:
    """Send a report if there is something new to say, and return it. Call it regularly.

    The function named by ``DATA_BRIDGE_ALERTS`` raises if the message did not leave: the next call
    then tries again.
    """
    path = getattr(settings, "DATA_BRIDGE_ALERTS", None)
    if not path:
        return None
    now = now or timezone.now()
    pipelines = get_pipelines()
    problems, recovered, ignored, last = [], [], [], None
    is_working = _is_working(now)
    for state in PipelineState.objects.with_activity().with_troubles():
        pipeline = pipelines.get(state.code)
        if pipeline is None or not _is_watched(state, pipeline):
            ignored.append(state.pk)
            continue
        if state.alerted_at:
            last = max(filter(None, [last, state.alerted_at]))
        problem = _find_problem(state, pipeline, now)
        if problem is None:
            if state.alerted_at:
                recovered.append(state)
        elif state.alerted_at or (
            problem.until - problem.since >= pipeline.alert_after
            # After a stop, give the worker the time to catch up.
            and not (problem.level == Level.LATE and is_working)
        ):
            problems.append(problem)
    # Turned off since the last message: nobody expects to hear of it again.
    PipelineState.objects.filter(pk__in=ignored).exclude(alerted_at=None).update(alerted_at=None)
    is_different = bool(recovered) or any(problem.is_new for problem in problems)
    wait = _PAUSE if is_different else _REMINDER
    if not (problems or recovered) or (last and now - last < wait):
        return None
    problems.sort(key=lambda one: (not one.is_new, one.since))
    report = Report(problems, recovered)
    import_string(path)(report)
    told = [problem.state.pk for problem in problems]
    PipelineState.objects.filter(pk__in=told).update(alerted_at=now)
    PipelineState.objects.filter(pk__in=[one.pk for one in recovered]).update(alerted_at=None)
    return report


def _is_watched(state, pipeline):
    """Whether someone expects this pipeline to work by itself."""
    return bool(
        pipeline.alert_after is not None
        and state.is_enabled
        and state.refresh_days != 0
        and not missing_settings(pipeline)
    )


def _is_working(now):
    """Whether imports were requested or executed lately."""
    recent = now - _PAUSE
    return Run.objects.filter(
        Q(created_at__gt=recent) | Q(started_at__gt=recent) | Q(finished_at__gt=recent)
    ).exists()


def _find_problem(state, pipeline, now):
    due = freshness(state, pipeline, now).next_refresh
    if due is None:  # A fixed edition that is loaded, or a trial that nothing repeats.
        return None
    if state.failures:
        level, since, until = Level.FAILING, state.troubled_since, state.failed_at
    elif state.copied_on:
        level, since, until = Level.COPY, state.troubled_since, state.published_at
    elif state.published_at and due < now:
        level, since, until = Level.LATE, due, now
    else:
        return None
    return Problem(state, level, since or until, until, is_new=state.alerted_at is None)
