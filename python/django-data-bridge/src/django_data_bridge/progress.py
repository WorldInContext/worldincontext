"""How far the imports are, and when they should end."""

import logging
import threading
from dataclasses import dataclass
from datetime import timedelta

from data_bridge import listen
from django.db import DatabaseError, connection
from django.db.models import Avg, F, Max
from django.utils import timezone

from .models import Run, RunProgress

logger = logging.getLogger(__name__)
#: How often the progress of a run is written, in seconds.
_PERIOD = 5


class Reporter:
    """Writes what a run reports, from a thread of its own.

    The run records everything in one transaction, which nobody else sees before its end. Another
    thread has another connection. SQLite only lets one connection write at a time: its runs only
    show their steps.
    """

    def __init__(self, run):
        self.run_id = run.pk
        self.is_useful = connection.vendor != "sqlite"
        self.latest = self.written = None
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._write_regularly, daemon=True)

    def __enter__(self):
        self.start_step()
        self.listening = listen(self._hear)
        self.listening.__enter__()
        if self.is_useful:
            self.thread.start()
        return self

    def __exit__(self, *error):
        self.listening.__exit__(*error)
        if self.is_useful:
            self.stopped.set()
            self.thread.join(timeout=_PERIOD)

    def start_step(self):
        self.latest, self.started_at = None, timezone.now()

    def _hear(self, done, total):
        self.latest = (done, total, self.started_at)

    def _write_regularly(self):
        row = RunProgress.objects.filter(pk=self.run_id)
        try:
            while not self.stopped.wait(_PERIOD):
                if self.latest == self.written:
                    continue
                self.written = self.latest
                if self.latest is None:
                    row.delete()
                    continue
                done, total, started_at = self.latest
                values = {"done": done, "total": total, "step_started_at": started_at}
                RunProgress.objects.update_or_create(pk=self.run_id, defaults=values)
            if self.written:
                row.delete()
        except DatabaseError:  # The run matters more than what it says of itself.
            logger.warning(
                "The progress of run %s is no longer written", self.run_id, exc_info=True
            )
        finally:
            connection.close()


@dataclass(frozen=True)
class BatchProgress:
    total: int
    counts: dict[str, int]
    #: The runs in progress. Each has ``progress``, a ``RunProgress`` or None.
    running: list[Run]
    #: The time left, roughly, or None if nothing tells it.
    left: timedelta | None

    @property
    def done(self):
        return self.total - sum(self.counts[name] for name in ("queued", "running"))

    @property
    def text_left(self):
        minutes = max(round((self.left or timedelta()).total_seconds() / 60), 1)
        if minutes < 60:
            return f"{minutes} min"
        # An estimate: no need for more than ten minutes of precision.
        hours, rest = divmod(round(minutes, -1), 60)
        return f"{hours} h {rest:02}" if rest else f"{hours} h"


def get_progress(batch) -> BatchProgress:
    runs = list(batch.runs.select_related("pipeline").order_by("pk"))
    counts = {status: 0 for status in Run.Status.values}
    for run in runs:
        counts[run.status] += 1
    running = [run for run in runs if run.status == Run.Status.RUNNING]
    said = RunProgress.objects.in_bulk([run.pk for run in running])
    for run in running:
        run.progress = said.get(run.pk)
    return BatchProgress(len(runs), counts, running, _estimate(batch, runs, running))


def _estimate(batch, runs, running):
    """The time left: as long as the last time, or as the average of this batch."""
    pending = [run for run in runs if run.status in (Run.Status.QUEUED, Run.Status.RUNNING)]
    if not pending:
        return None
    took = F("finished_at") - F("started_at")
    finished = Run.objects.filter(status=Run.Status.SUCCEEDED, started_at__isnull=False)
    codes = {run.pipeline_id for run in pending}
    last = finished.filter(pipeline__in=codes).values("pipeline").annotate(last=Max("pk"))
    known = dict(
        finished.filter(pk__in=[one["last"] for one in last])
        .annotate(took=took)
        .values_list("pipeline", "took")
    )
    average = finished.filter(batch=batch).aggregate(average=Avg(took))["average"]
    if average is None and not known:
        return None
    left, now = timedelta(), timezone.now()
    for run in pending:
        expected = known.get(run.pipeline_id, average or timedelta())
        if run.status == Run.Status.RUNNING:
            expected = max(expected - (now - run.started_at), _left_in_step(run, now))
        left += expected
    return left


def _left_in_step(run, now):
    said = run.progress
    if not said or not said.done:
        return timedelta()
    return (now - said.step_started_at) / said.done * (said.total - said.done)
