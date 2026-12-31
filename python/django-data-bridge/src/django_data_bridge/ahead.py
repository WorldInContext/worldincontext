"""Download the files of the next imports while the current one is recorded.

Imports are still read and recorded one after the other, in the declared order: only the wait for
the sources is shared. The files stay in the process that runs the batch. If it stops, nothing is
lost but these downloads.
"""

import logging
import shutil
import tempfile
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from data_bridge import listen, report
from django.conf import settings
from django.db import connection

from .models import Run, Snapshot
from .pipelines import Pipeline, get_pipelines

logger = logging.getLogger(__name__)
#: Files that wait to be recorded: beyond either limit, no other download starts.
_MOST_FILES = 60
_MOST_BYTES = 3 * 1024**3
_PERIOD = 0.5
#: How long to wait for a site that another download is asking, in seconds.
_PATIENCE = 300


class Download:
    """A file that is being downloaded for a run, or that waits for it."""

    def __init__(self, run_id, pipeline, site):
        self.run_id, self.pipeline, self.site = run_id, pipeline, site
        self.folder = None
        self.dataset = self.sha256 = self.error = self.progress = None
        self.size = 0
        self.is_dropped = False
        self.done = threading.Event()

    @property
    def path(self):
        return Path(self.folder) / "data"

    def execute(self):
        try:
            self.folder = tempfile.mkdtemp(prefix="data-bridge-ahead-")
            self.dataset = self.pipeline.provider.describe()
            with listen(self._hear):
                self.sha256 = self.pipeline.provider.fetch(self.dataset, self.path)
            self.size = self.path.stat().st_size
        except Exception as error:  # Raised again in the run, which knows what to do with it.
            self.error = error
        finally:
            self.done.set()
            if self.is_dropped:
                self.delete()

    def _hear(self, done, total):
        self.progress = (done, total)

    def drop(self):
        self.is_dropped = True
        if self.done.is_set():
            self.delete()

    def delete(self):
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)


class Downloads:
    """The downloads of this process. A site is only asked for one file at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sites = defaultdict(threading.Lock)
        self.waiting: list[Download] = []
        self.started: dict[int, Download] = {}
        self.threads = 0

    def plan(self, run):
        """Choose what to download while ``run`` is executed."""
        most = getattr(settings, "DATA_BRIDGE_DOWNLOADS_AHEAD", 0)
        if not most or not run.batch_id:
            return
        found = _next_downloads(run)
        with self.lock:
            wanted = {run.pk, *(one.run_id for one in found)}
            for run_id in self.started.keys() - wanted:  # Such as a run that was given up.
                self.started.pop(run_id).drop()
            self.waiting = [one for one in found if one.run_id not in self.started]
            missing = min(most, len(self.waiting)) - self.threads
            self.threads += max(missing, 0)
        for _ in range(missing):
            # A daemon, so that a worker can stop without waiting for the end of a download.
            threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        try:
            while download := self._choose():
                try:
                    download.execute()
                finally:
                    self.sites[download.site].release()
        finally:
            connection.close()  # A provider may have read its settings there.

    def _choose(self):
        """The first download whose site is free, or None when this thread is no longer useful."""
        while True:
            with self.lock:
                kept = self.started.values()
                is_full = len(kept) >= _MOST_FILES or sum(d.size for d in kept) >= _MOST_BYTES
                if is_full or not self.waiting:
                    self.threads -= 1
                    return None
                for download in self.waiting:
                    if self.sites[download.site].acquire(blocking=False):
                        self.waiting.remove(download)
                        self.started[download.run_id] = download
                        return download
            time.sleep(_PERIOD)

    def take(self, run):
        """The download of a run once it is over, or None if it was not started."""
        with self.lock:
            self.waiting = [one for one in self.waiting if one.run_id != run.pk]
            download = self.started.get(run.pk)
        if download is None:
            return None
        while not download.done.wait(_PERIOD):
            if download.progress:
                report(*download.progress)
        with self.lock:
            self.started.pop(run.pk, None)
        return download

    @contextmanager
    def asking(self, pipeline):
        """Keep the other downloads away from the site of a pipeline that asks it by itself.

        Not for ever: a run that only waits would be considered lost.
        """
        site = self.sites[site_of(pipeline)]
        is_ours = site.acquire(timeout=_PATIENCE)
        try:
            yield
        finally:
            if is_ours:
                site.release()


def site_of(pipeline):
    """The site that a pipeline asks, without its first names: they often share their limits."""
    host = urlsplit(pipeline.provider.describe().url).hostname or ""
    return ".".join(host.split(".")[-2:]) or pipeline.provider.name


def _next_downloads(run):
    pipelines = get_pipelines()
    queued = run.batch.runs.filter(status=Run.Status.QUEUED, pk__gt=run.pk)
    found = []
    # What follows another import may be skipped: its file could be useless.
    for one in queued.filter(is_requested=True, pipeline__is_enabled=True).select_related(
        "pipeline"
    )[:_MOST_FILES]:
        pipeline = pipelines.get(one.pipeline.code)
        if pipeline is None or not _can_be_ahead(pipeline):
            continue
        found.append(Download(one.pk, pipeline, site_of(pipeline)))
    return found


def _can_be_ahead(pipeline):
    if pipeline.provider is None or type(pipeline).fetch is not Pipeline.fetch:
        return False  # What it asks for may depend on what the current import records.
    if pipeline.provider.get_missing_settings():
        return False
    sha256 = pipeline.provider.describe().sha256
    return not sha256 or not (
        Snapshot.objects.filter(provider=pipeline.provider.name, sha256=sha256)
        .exclude(file="")
        .exists()
    )


downloads = Downloads()
