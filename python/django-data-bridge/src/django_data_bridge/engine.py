"""Run a pipeline: fetch, read, compare with the last time, and record the difference."""

import hashlib
import logging
import shutil
import tempfile
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from data_bridge import Changes, SourceRefused, SourceUnavailable, compare, find_cause, report
from django.core.files import File
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from providerkit import Fallback, InvalidFile, call_with_fallback

from .ahead import downloads
from .models import Batch, Issue, PipelineState, RecordedFact, Run, Snapshot, shorten
from .pipelines import get_pipeline, get_pipelines, in_order
from .progress import Reporter

logger = logging.getLogger(__name__)
_BATCH = 500
_CAUSES = {
    SourceUnavailable: Run.Cause.UNAVAILABLE,
    SourceRefused: Run.Cause.REFUSED,
}


class TooManyWithdrawals(Exception):
    """The source lost so many facts that it is probably broken."""


class TooManyIssues(Exception):
    """So many facts cannot be used that the source or the pipeline is probably wrong."""


class UnreadableFile(Exception):
    """The provider cannot read the file: it is damaged, or the source has changed its format."""


def create_run(code, *, allow_withdrawals=False, batch=None, is_requested=True):
    """A queued run, for ``execute()``."""
    pipeline = get_pipeline(code)
    state, _ = PipelineState.objects.get_or_create(code=code, defaults={"name": pipeline.name})
    return Run.objects.create(
        pipeline=state, allow_withdrawals=allow_withdrawals, batch=batch, is_requested=is_requested
    )


@transaction.atomic
def create_batch(codes, *, allow_withdrawals=False, reason=Batch.Reason.SELECTION):
    """Queue pipelines and all that follows them, in the right order. See ``next_run()``.

    ``allow_withdrawals`` only applies to ``codes``, not to what follows them.
    """
    batch = Batch.objects.create(reason=reason)
    for code in in_order(codes):
        requested = code in codes
        create_run(
            code,
            allow_withdrawals=allow_withdrawals and requested,
            batch=batch,
            is_requested=requested,
        )
    return batch


def start(*codes, **options):
    """Ask the task worker to run pipelines, once the current transaction is committed.

    The options are those of ``create_batch()``.
    """
    batch = create_batch(codes, **options)
    transaction.on_commit(partial(hand_over, batch))
    return batch


def start_everything():
    """Load every source that is enabled, and keep them up to date from then on.

    None if imports are pending.
    """
    if Run.objects.pending().exists():
        return None
    return start(*enabled_codes(), reason=Batch.Reason.EVERYTHING)


def enabled_codes():
    """The pipelines that nobody turned off."""
    disabled = PipelineState.objects.filter(is_enabled=False).values_list("code", flat=True)
    return [code for code in get_pipelines() if code not in set(disabled)]


def hand_over(batch):
    """Give the next run of a batch to the task worker. It asks for the following one itself."""
    from .tasks import run_pipeline

    if run := next_run(batch):
        run_pipeline.enqueue(run.pk)


def next_run(batch):
    """The next run of a batch, or None at the end. Those that would be useless are skipped."""
    for run in batch.runs.filter(status=Run.Status.QUEUED).order_by("pk"):
        reason = _reason_to_skip(run)
        if not reason:
            return run
        Run.objects.filter(pk=run.pk, status=Run.Status.QUEUED).update(
            status=Run.Status.SKIPPED, step=reason[:200], finished_at=timezone.now()
        )
    return None


def _reason_to_skip(run):
    pipelines = get_pipelines()
    code = run.pipeline.code
    if code not in pipelines:
        return "No longer in DATA_BRIDGE_PIPELINES."
    if not run.pipeline.is_enabled:
        return "Disabled."
    if missing := missing_settings(pipelines[code]):
        return f"Not configured: set {', '.join(missing)}"
    needs = pipelines[code].needs
    loaded = PipelineState.objects.filter(code__in=needs).exclude(published_at=None)
    if missing := set(needs) - set(loaded.values_list("code", flat=True)):
        return f"Needs first: {', '.join(sorted(missing))}"
    if run.is_requested:
        return None
    causes = [
        one.code
        for one in pipelines.values()
        if code in one.followed_by
        or (pipelines[code].follows_everything and not one.follows_everything)
    ]
    succeeded = run.batch.runs.filter(pipeline__code__in=causes, status=Run.Status.SUCCEEDED)
    if not succeeded.exists():
        return "What it follows did not succeed."
    # Someone who runs a pipeline may have changed what its followers depend on, such as an order
    # of preference: only the automatic refresh saves their work.
    if run.batch.reason != Batch.Reason.REFRESH or run.pipeline.published_at is None:
        return None
    if succeeded.exclude(created=0, updated=0, withdrawn=0).exists():
        return None
    return "Nothing changed in what it follows."


def missing_settings(pipeline):
    """What must be set before asking the source, unless a copy can replace it."""
    missing = pipeline.provider.get_missing_settings() if pipeline.provider else []
    if missing and Snapshot.objects.filter(
        provider=pipeline.provider.name, copied_on__isnull=False
    ).exclude(file=""):
        return []
    return missing


def execute(run):
    """Execute a queued run here and now. Its failure is recorded in it, not raised."""
    claimed = Run.objects.filter(pk=run.pk, status=Run.Status.QUEUED).update(
        status=Run.Status.RUNNING, started_at=timezone.now()
    )
    run.refresh_from_db()
    if not claimed:  # A task queue may deliver the same task twice.
        return run
    try:
        with Reporter(run) as reporter:
            downloads.plan(run)
            _execute(run, get_pipeline(run.pipeline.code), reporter)
    except BaseException as error:
        logger.exception("Run %s of %s failed", run.pk, run.pipeline.code)
        # Counters set before a rollback describe nothing.
        Run.objects.filter(pk=run.pk).update(
            status=Run.Status.FAILED,
            error=f"{type(error).__name__}: {error}",
            cause=_CAUSES.get(find_cause(error), ""),
            finished_at=timezone.now(),
        )
        run.refresh_from_db()
        if not isinstance(error, Exception):  # Such as the worker being stopped.
            raise
    return run


def _step(run, text, reporter):
    run.step = text
    run.save(update_fields=["step"])
    reporter.start_step()


def _execute(run, pipeline, reporter):
    with tempfile.TemporaryDirectory(prefix="data-bridge-") as folder:
        if pipeline.provider is None:
            _step(run, "Reading", reporter)
            dataset, facts = None, list(pipeline.facts((), None))
        else:
            _step(run, "Fetching the file", reporter)
            dataset = pipeline.provider.describe()
            facts = _load(run, pipeline, dataset, Path(folder) / "data", reporter)
    _step(run, f"Recording what changed among {len(facts)} facts", reporter)
    with downloads.asking(pipeline) if pipeline.asks_while_recording else nullcontext():
        _publish(run, pipeline, dataset, facts)
    if run.snapshot and pipeline.keep_files:
        _delete_former_files(run.snapshot, pipeline.keep_files)


def _delete_former_files(current, keep):
    """Only once the current one is recorded: until then, the former one may still be needed."""
    others = Snapshot.objects.filter(provider=current.provider).exclude(pk=current.pk)
    for snapshot in others.exclude(file="").order_by("-pk")[keep - 1 :]:
        snapshot.file.delete(save=False)
        snapshot.save()


def _load(run, pipeline, dataset, path, reporter):
    """Return the facts of the source and set the snapshot, downloading it only if needed.

    If the source cannot be reached, or sends a file that is not the right one, a copy kept here
    can take its place: see ``_find_fallback()``.
    """
    provider = pipeline.provider

    def use(snapshot):
        run.snapshot = snapshot
        run.save(update_fields=["snapshot", "source_error"])
        _step(run, "Reading", reporter)
        return _read(pipeline, dataset, path)

    def ask():
        sha256 = _download(run, pipeline, dataset, path)
        _check(pipeline, dataset, path)
        # Kept before it is read: what took hours to download must survive a mistake in the code.
        return use(keep_file(provider, dataset, path, sha256))

    if dataset.sha256:
        kept = Snapshot.objects.filter(provider=provider.name, sha256=dataset.sha256).first()
        if kept and kept.has_file:
            _write(kept, path)
            return use(kept)
    outcome = call_with_fallback(
        ask,
        lambda: _find_fallback(run.pipeline, pipeline, dataset, path),
        (*provider.unreachable_errors, InvalidFile, UnreadableFile),
    )
    if outcome.fallback is None:
        return outcome.value
    facts, run.snapshot = outcome.value
    run.source_error = str(outcome.error)
    run.save(update_fields=["snapshot", "source_error"])
    logger.warning(
        "%s: a copy of %s is used. %s", run.pipeline.code, run.snapshot.day, outcome.error
    )
    return facts


def _read(pipeline, dataset, path):
    return list(pipeline.facts(_records(pipeline.provider, path), dataset))


def _records(provider, path):
    """The records of a file. Each provider fails in its own way: here, always in the same one."""
    try:
        yield from provider.read(path)
    except Exception as error:
        raise UnreadableFile(
            f"This file cannot be read: {type(error).__name__}: {error}"
        ) from error


def _check(pipeline, dataset, path):
    if pipeline.may_be_empty and not path.stat().st_size:
        return
    pipeline.provider.check(dataset, path)


def _download(run, pipeline, dataset, path):
    """Write the source to ``path``, unless it was downloaded ahead, and return its SHA-256."""
    if ahead := downloads.take(run):
        try:
            if ahead.error:
                raise ahead.error
            if ahead.dataset == dataset:
                shutil.move(ahead.path, path)
                return ahead.sha256
        finally:
            ahead.delete()
    with downloads.asking(pipeline):
        return pipeline.fetch(dataset, path)


def _find_fallback(state, pipeline, dataset, path):
    """The facts and the snapshot that replace the source, or None to keep what is recorded.

    What the provider finds by its own means is kept as a copy, next to those added by hand. The
    most recent one that can be read is used.
    """
    provider = pipeline.provider
    path.unlink(missing_ok=True)  # The source may have given a part of it.
    try:
        found = provider.find_fallback("fetch", dataset, path)
        if found is not None:
            _check(pipeline, dataset, path)
    except (*provider.unreachable_errors, InvalidFile) as error:
        logger.warning("%s: its fallback cannot be used either. %s", state.code, error)
        found = None
    copies = []
    if found is not None:
        with path.open("rb") as file:
            sha256 = hashlib.file_digest(file, "sha256").hexdigest()
        if not dataset.sha256 or sha256 == dataset.sha256.lower():
            day = found.day or timezone.localdate()
            copies = [keep_file(provider, dataset, path, sha256, copied_on=day)]
        else:
            logger.warning("%s: %s is another file.", state.code, found.origin or "its fallback")
    if not dataset.sha256:
        copies = _find_copies(state, pipeline, dataset)
    for kept in copies:
        _write(kept, path)
        try:
            _check(pipeline, dataset, path)
            facts = _read(pipeline, dataset, path)
        except (InvalidFile, UnreadableFile) as error:
            logger.warning("%s: the copy of %s is left out. %s", state.code, kept.day, error)
            continue
        if facts or pipeline.may_be_empty:
            return Fallback((facts, kept), str(kept), kept.day)
        logger.warning("%s: the copy of %s is left out. It is empty.", state.code, kept.day)
    return None


def _write(snapshot, path):
    with snapshot.file.open("rb") as source, path.open("wb") as copy:
        shutil.copyfileobj(source, copy)


def _find_copies(state, pipeline, dataset):
    """The copies that can replace the source, the latest first.

    Never one that is older than what is recorded. One that is already in use is read again: the
    run then says that the data is still that of the copy, and the source is asked again later.
    """
    # Another address is often another edition.
    copies = Snapshot.objects.filter(provider=pipeline.provider.name, url=dataset.url)
    if state.published_at is None:
        return _latest_first(copies)
    done = state.runs.filter(status=Run.Status.SUCCEEDED).exclude(snapshot=None)
    current = done.values_list("snapshot", flat=True).first() or 0
    day = state.copied_on or timezone.localdate(state.published_at)
    wanted = Q(copied_on__gt=day) | Q(copied_on=day, pk__gt=current)
    if state.copied_on:
        wanted |= Q(pk=current)
    return _latest_first(copies.filter(wanted))


def _latest_first(snapshots):
    found = sorted(snapshots.exclude(file=""), key=lambda one: (one.day, one.pk), reverse=True)
    return (one for one in found if one.has_file)


def latest_file(provider):
    """The snapshot with the latest file of a provider, or None.

    Files kept before they were checked may be web pages: these are left out.
    """
    for snapshot in _latest_first(Snapshot.objects.filter(provider=provider.name)):
        with snapshot.file.open("rb") as file:
            try:
                provider.check_source_file(file)
            except InvalidFile:
                continue
        return snapshot
    return None


def keep_file(provider, dataset, path, sha256, *, copied_on=None):
    """Keep the file of ``path`` and return its snapshot.

    ``copied_on`` is for a file that someone got from the source by hand: the day they did.
    """
    snapshot = Snapshot.objects.filter(provider=provider.name, sha256=sha256).first()
    if snapshot is None:
        snapshot = Snapshot(provider=provider.name, sha256=sha256)
    if copied_on:
        snapshot.copied_on = copied_on
    if not snapshot.has_file:
        for name in ("version", "url", "publisher", "license", "license_url", "citation"):
            setattr(snapshot, name, getattr(dataset, name))
        snapshot.size = path.stat().st_size
        name = Path(urlsplit(dataset.url).path).name or "data"
        with path.open("rb") as file:
            snapshot.file.save(name, File(file), save=False)
        snapshot.save()
    elif copied_on:
        snapshot.url = dataset.url
        snapshot.save()
    return snapshot


def _publish(run, pipeline, dataset, facts):
    """Record the facts in one transaction, or in several: see ``Pipeline.record_by``."""
    sink = pipeline.get_sink()
    tried, failures = set(), {}
    if pipeline.record_by:
        while left := _record_some(run, pipeline, facts, sink, tried, failures):
            report(len(tried), len(tried) + left)
    with transaction.atomic():
        _record_all(run, pipeline, dataset, facts, sink, tried, failures)


def _record_some(run, pipeline, facts, sink, tried, failures):
    """Record the next facts in a transaction of their own, and return how many are left.

    None if they are few enough for ``_record_all()``, which has recorded nothing yet.
    """
    with transaction.atomic():
        # Writing first locks the row on every database, so that concurrent runs take turns.
        PipelineState.objects.filter(pk=run.pipeline_id).update(updated_at=timezone.now())
        recorded, changes = _compare(run, pipeline, facts)
        waiting = [key for key in (*changes.updated, *changes.created) if key not in tried]
        if len(waiting) <= pipeline.record_by:
            return None
        if not tried:
            pipeline.prepare()
        some = set(waiting[: pipeline.record_by])
        part = Changes(
            created={key: fact for key, fact in changes.created.items() if key in some},
            updated={key: fact for key, fact in changes.updated.items() if key in some},
            fingerprints=changes.fingerprints,
        )
        _targets, failed = _apply(run, sink, recorded, part)
    tried |= some
    failures |= failed
    _count(run, part, failed)
    return len(waiting) - len(some)


def _record_all(run, pipeline, dataset, facts, sink, tried, failures):
    """Record what is left, then all that concerns the import as a whole."""
    PipelineState.objects.filter(pk=run.pipeline_id).update(
        published_at=timezone.now(),
        signature=pipeline.signature(),
        copied_on=run.snapshot.day if run.source_error else None,
    )
    recorded, changes = _compare(run, pipeline, facts)
    unchanged = changes.unchanged - run.created - run.updated
    for key in tried:  # Those that failed are for the next run.
        changes.created.pop(key, None)
        changes.updated.pop(key, None)
    if not tried:
        pipeline.prepare()
    targets, failed = _apply(run, sink, recorded, changes)
    failures = {**failures, **failed}
    issues = [(item.key, item.reason) for item in changes.rejected] + list(failures.items())
    if len(issues) > pipeline.max_set_aside_share * len(facts):
        examples = "; ".join(f"{key}: {reason}" for key, reason in issues[:3])
        raise TooManyIssues(f"{len(issues)} facts cannot be used, out of {len(facts)}. {examples}")
    pipeline.finish(dataset)

    Issue.objects.bulk_create(
        [Issue(run=run, key=key, reason=reason) for key, reason in issues], batch_size=_BATCH
    )
    _count(run, changes, failed)
    moved = sum(key in targets and key not in failed for key in changes.kept)
    run.updated += moved
    run.unchanged = unchanged - moved
    run.set_aside = len(issues)
    run.status = Run.Status.SUCCEEDED
    run.step = ""
    run.finished_at = timezone.now()
    run.save()


def _count(run, changes, failures):
    for name in ("created", "updated", "withdrawn"):
        done = sum(key not in failures for key in getattr(changes, name))
        setattr(run, name, getattr(run, name) + done)


def _compare(run, pipeline, facts):
    recorded = {fact.key: fact for fact in RecordedFact.objects.filter(pipeline=run.pipeline_id)}
    known = {key: fact.fingerprint for key, fact in recorded.items()}
    changes = compare(known, facts, shorten)
    lost = len(changes.withdrawn)
    if lost > pipeline.max_withdrawn_share * len(recorded) and not run.allow_withdrawals:
        raise TooManyWithdrawals(
            f"{lost} of the {len(recorded)} facts recorded are no longer in the source. "
            "Check it, then run again and allow the withdrawals."
        )
    return recorded, changes


def _apply(run, sink, recorded, changes):
    targets, failures = sink.apply(changes, {key: fact.target for key, fact in recorded.items()})
    _remember(run, recorded, changes, targets, failures)
    return targets, failures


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
    updated += [recorded[key] for key in changes.kept if key in targets]
    for fact in updated:
        if fact.key in changes.kept:
            fact.run = run
        elif fact.key not in failures:  # Otherwise the next run tries again.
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
