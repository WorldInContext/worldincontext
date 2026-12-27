"""Run a pipeline: fetch, read, compare with the last time, and record the difference."""

import logging
import shutil
import tempfile
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from data_bridge import compare, download
from django.core.files import File
from django.db import transaction
from django.utils import timezone

from .models import Issue, PipelineState, RecordedFact, Run, Snapshot
from .pipelines import get_pipeline

logger = logging.getLogger(__name__)
_BATCH = 500


class TooManyWithdrawals(Exception):
    """The source lost so many facts that it is probably broken."""


class TooManyIssues(Exception):
    """So many facts cannot be used that the source or the pipeline is probably wrong."""


def create_run(code, *, allow_withdrawals=False):
    """A queued run, for ``execute()``."""
    pipeline = get_pipeline(code)
    state, _ = PipelineState.objects.get_or_create(code=code, defaults={"name": pipeline.name})
    return Run.objects.create(pipeline=state, allow_withdrawals=allow_withdrawals)


def start(code, *, allow_withdrawals=False):
    """Ask the task worker to run a pipeline, once the current transaction is committed."""
    from .tasks import run_pipeline

    run = create_run(code, allow_withdrawals=allow_withdrawals)
    transaction.on_commit(partial(run_pipeline.enqueue, run.pk))
    return run


def execute(run):
    """Execute a queued run here and now. Its failure is recorded in it, not raised."""
    claimed = Run.objects.filter(pk=run.pk, status=Run.Status.QUEUED).update(
        status=Run.Status.RUNNING, started_at=timezone.now()
    )
    run.refresh_from_db()
    if not claimed:  # A task queue may deliver the same task twice.
        return run
    try:
        _execute(run, get_pipeline(run.pipeline.code))
    except BaseException as error:
        logger.exception("Run %s of %s failed", run.pk, run.pipeline.code)
        # Counters set before a rollback describe nothing.
        Run.objects.filter(pk=run.pk).update(
            status=Run.Status.FAILED,
            error=f"{type(error).__name__}: {error}",
            finished_at=timezone.now(),
        )
        run.refresh_from_db()
        if not isinstance(error, Exception):  # Such as the worker being stopped.
            raise
    return run


def _step(run, text):
    run.step = text
    run.save(update_fields=["step"])


def _execute(run, pipeline):
    with tempfile.TemporaryDirectory(prefix="data-bridge-") as folder:
        dataset, records = None, ()
        if pipeline.provider is not None:
            _step(run, "Fetching the file")
            path = Path(folder) / "data"
            dataset = pipeline.provider.describe()
            run.snapshot = _fetch(pipeline.provider, dataset, path)
            run.save(update_fields=["snapshot"])
            records = pipeline.provider.read(path)
        _step(run, "Reading")
        facts = list(pipeline.facts(records, dataset))
    _step(run, f"Recording what changed among {len(facts)} facts")
    with transaction.atomic():
        _publish(run, pipeline, dataset, facts)


def _fetch(provider, dataset, path):
    """Put the file in ``path`` and return its snapshot, downloading it only if needed."""
    if dataset.sha256:
        kept = Snapshot.objects.filter(provider=provider.name, sha256=dataset.sha256).first()
        if kept and kept.file.storage.exists(kept.file.name):
            with kept.file.open("rb") as source, path.open("wb") as copy:
                shutil.copyfileobj(source, copy)
            return kept
    sha256 = download(dataset.url, path, sha256=dataset.sha256)
    snapshot = Snapshot.objects.filter(provider=provider.name, sha256=sha256).first()
    if snapshot is None:
        snapshot = Snapshot(provider=provider.name, sha256=sha256)
    if not snapshot.file or not snapshot.file.storage.exists(snapshot.file.name):
        for name in ("version", "url", "publisher", "license", "license_url", "citation"):
            setattr(snapshot, name, getattr(dataset, name))
        snapshot.size = path.stat().st_size
        name = Path(urlsplit(dataset.url).path).name or "data"
        with path.open("rb") as file:
            snapshot.file.save(name, File(file), save=False)
        snapshot.save()
    return snapshot


def _publish(run, pipeline, dataset, facts):
    # Writing first locks the row on every database, so that concurrent runs take turns.
    PipelineState.objects.filter(pk=run.pipeline_id).update(published_at=timezone.now())
    recorded = {fact.key: fact for fact in RecordedFact.objects.filter(pipeline=run.pipeline_id)}
    changes = compare({key: fact.fingerprint for key, fact in recorded.items()}, facts)

    lost = len(changes.withdrawn)
    if lost > pipeline.max_withdrawn_share * len(recorded) and not run.allow_withdrawals:
        raise TooManyWithdrawals(
            f"{lost} of the {len(recorded)} facts recorded are no longer in the source. "
            "Check it, then run again and allow the withdrawals."
        )

    pipeline.prepare()
    targets, failures = pipeline.get_sink().apply(
        changes, {key: fact.target for key, fact in recorded.items()}
    )
    issues = [(item.key, item.reason) for item in changes.rejected] + list(failures.items())
    if len(issues) > pipeline.max_set_aside_share * len(facts):
        examples = "; ".join(f"{key}: {reason}" for key, reason in issues[:3])
        raise TooManyIssues(f"{len(issues)} facts cannot be used, out of {len(facts)}. {examples}")
    _remember(run, recorded, changes, targets, failures)
    pipeline.finish(dataset)

    Issue.objects.bulk_create(
        [Issue(run=run, key=key, reason=reason) for key, reason in issues], batch_size=_BATCH
    )
    for name in ("created", "updated", "withdrawn"):
        setattr(run, name, sum(key not in failures for key in getattr(changes, name)))
    run.unchanged = changes.unchanged
    run.set_aside = len(issues)
    run.status = Run.Status.SUCCEEDED
    run.step = ""
    run.finished_at = timezone.now()
    run.save()


def _remember(run, recorded, changes, targets, failures):
    RecordedFact.objects.bulk_create(
        [
            RecordedFact(
                pipeline_id=run.pipeline_id,
                key=key,
                key_digest=RecordedFact.digest(key),
                fingerprint=changes.fingerprints[key],
                target=targets.get(key, ""),
                run=run,
            )
            for key in changes.created
            if key not in failures
        ],
        batch_size=_BATCH,
    )
    updated = [recorded[key] for key in changes.updated if key not in failures or key in targets]
    for fact in updated:
        if fact.key not in failures:  # Otherwise the next run tries again.
            fact.fingerprint = changes.fingerprints[fact.key]
            fact.run = run
        fact.target = targets.get(fact.key, fact.target)
        fact.updated_at = timezone.now()
    RecordedFact.objects.bulk_update(
        updated, ["fingerprint", "target", "run", "updated_at"], batch_size=_BATCH
    )
    gone = [recorded[key].pk for key in changes.withdrawn if key not in failures]
    for start_at in range(0, len(gone), _BATCH):
        RecordedFact.objects.filter(pk__in=gone[start_at : start_at + _BATCH]).delete()
