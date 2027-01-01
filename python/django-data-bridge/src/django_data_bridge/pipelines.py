"""What a project declares: where data comes from, what it means, and where it goes."""

import logging
import pkgutil
from collections.abc import Iterable, Iterator, Mapping
from datetime import timedelta
from graphlib import TopologicalSorter
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Protocol

from data_bridge import Changes, DataProvider, Dataset, Fact, Rejection, fingerprint
from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


class Sink(Protocol):
    """Where facts are recorded."""

    def apply(
        self, changes: Changes, targets: Mapping[str, str]
    ) -> tuple[Mapping[str, str], Mapping[str, str]]:
        """Record ``changes`` and return the new targets and the failures, by key.

        A target is a short text that finds again what was written for a fact. ``targets``
        holds those of all the facts recorded before. A failure is the reason why one fact
        was left as it was: the others are still recorded. It can come with a target, if what
        was recorded for the fact has moved. Raise to give up everything.

        A fact of ``changes.kept`` did not change: ignore it, or return its new target if it had
        to be written elsewhere.

        Called in a transaction, on the default database.
        """


class Pipeline:
    """One import. Subclass it, and declare the subclass in ``DATA_BRIDGE_PIPELINES``."""

    #: Stable identifier: changing it would import everything again.
    code: str
    name: str
    #: Where the data comes from, or None for data computed from the database.
    provider: DataProvider | None = None
    #: Codes of the pipelines to run after each success, such as those that compute from it. The
    #: automatic refresh and a retry leave them out when nothing changed.
    followed_by: tuple[str, ...] = ()
    #: Run it at the end of every batch, after all the others: for a summary of all that is
    #: recorded. As with ``followed_by``, it is left out when nothing changed.
    follows_everything: bool = False
    #: Codes of the pipelines that must have succeeded once before this one can run.
    needs: tuple[str, ...] = ()
    #: Codes of the pipelines to run first when they run together, even if they then fail.
    after: tuple[str, ...] = ()
    #: Whether a success without any fact is normal, such as before the first vote of a term.
    may_be_empty: bool = False
    #: How often to ask the source again. None for a fixed edition or a computation: it then
    #: runs again when its declaration changes, or when it follows another pipeline.
    refresh_every: timedelta | None = None
    #: Whether the sink asks the source again while it records. No other file of this site is then
    #: downloaded at the same time.
    asks_while_recording: bool = False
    #: Record so many facts at a time, for a sink that takes hours: what is recorded is kept if the
    #: run stops, and the next one goes on from there. Each fact must then make sense without the
    #: others. None to record everything or nothing.
    record_by: int | None = None
    #: Increase it when the facts would be different from the same source: databases that
    #: already have them are then brought up to date.
    revision: int = 1
    #: How many files of the source to keep, the latest first. None for all: too much for a large
    #: file that changes every day. What was recorded from the others stays.
    keep_files: int | None = None
    #: A run that lasts longer is considered lost, because its worker was killed or restarted.
    max_duration: timedelta = timedelta(minutes=30)
    #: How long it must have been failing, late or replaced by a copy before someone is told: see
    #: ``DATA_BRIDGE_ALERTS``. None to never tell.
    alert_after: timedelta | None = timedelta(days=3)
    #: Refuse a run that would withdraw more than this share of the facts. A source that
    #: suddenly loses half of its content is more often broken than right.
    max_withdrawn_share: float = 0.1
    #: Refuse a run that would set aside more than this share of the facts it reads.
    max_set_aside_share: float = 0.5

    def fetch(self, dataset: Dataset, path: Path) -> str:
        """Write the source to ``path`` and return its SHA-256.

        Override it to tell the provider what to ask for, when that depends on the database.
        """
        if self.provider is None:
            raise NotImplementedError
        return self.provider.fetch(dataset, path)

    def facts(self, records: Iterable[Any], dataset: Dataset | None) -> Iterable[Fact | Rejection]:
        """Turn the records of the provider into facts for the sink."""
        return records

    def get_sink(self) -> Sink:
        raise NotImplementedError

    def prepare(self):
        """Create what the facts refer to. Called in the transaction, before the sink.

        With ``record_by``, it is called in the first transaction only.
        """

    def finish(self, dataset: Dataset | None):
        """Update what depends on the facts. Called in the transaction, after the sink."""

    def signature(self) -> str:
        """Changes when the code asks for another edition, or makes other facts from it."""
        dataset = self.provider.describe() if self.provider else None
        edition = [dataset.version, dataset.url, dataset.sha256] if dataset else []
        return fingerprint([self.revision, *edition])


def get_pipelines() -> dict[str, Pipeline]:
    """The pipelines of ``DATA_BRIDGE_PIPELINES``, by code and in that order.

    An entry is the path of a class, or a pattern such as ``"myproject.*.pipelines"``: every
    pipeline that the ``pipelines`` module of any package of ``myproject`` defines or imports.
    ``"myproject.**.pipelines"`` also looks in the packages inside them, at any depth.

    ``DATA_BRIDGE_PIPELINE_SOURCES`` adds those that are not classes, such as pipelines described
    in the database. Each entry is the path of a function that returns ``Pipeline`` objects. It is
    called each time, even before the database exists.

    A class that several patterns find keeps its first place: a pattern can put some packages first.
    """
    pipelines: dict[str, Pipeline] = {}
    for path in getattr(settings, "DATA_BRIDGE_PIPELINES", []):
        for pipeline_class in _find(path) if "*" in path else [import_string(path)]:
            pipeline = pipeline_class()
            if type(pipelines.get(pipeline.code)) is pipeline_class and "*" in path:
                continue
            if pipeline.code in pipelines:
                raise ValueError(f"Two pipelines have the code '{pipeline.code}'.")
            pipelines[pipeline.code] = pipeline
    for path in getattr(settings, "DATA_BRIDGE_PIPELINE_SOURCES", []):
        for pipeline in import_string(path)():
            if pipeline.code in pipelines:
                # Data must not be able to stop the project, nor to take the place of its code.
                logger.error("Pipeline %s of %s is ignored: known code.", pipeline.code, path)
                continue
            pipelines[pipeline.code] = pipeline
    return pipelines


def in_order(codes: Iterable[str]) -> list[str]:
    """``codes`` and all that follows them, each once and after those it depends on."""
    pipelines = get_pipelines()
    included, waiting = set(), list(codes)
    while waiting:
        code = waiting.pop()
        if code not in included:
            included.add(code)
            waiting += pipelines[code].followed_by
    last = {code for code, pipeline in pipelines.items() if pipeline.follows_everything}
    if included:
        included |= last
    before = {
        code: {*pipelines[code].needs, *pipelines[code].after} & included
        for code in pipelines
        if code in included
    }
    for code in included:
        for follower in pipelines[code].followed_by:
            before[follower].add(code)
        if code in last:
            before[code] |= included - last
    # Among those that can run at the same moment, keep the order of the declarations.
    rank = {code: position for position, code in enumerate(pipelines)}
    sorter = TopologicalSorter(before)
    sorter.prepare()
    ordered = []
    while sorter.is_active():
        ready = sorted(sorter.get_ready(), key=rank.__getitem__)
        ordered += ready
        sorter.done(*ready)
    return ordered


def find_causes(code: str, pipelines: dict[str, Pipeline]) -> set[str]:
    """Codes of the pipelines that ``code`` follows."""
    is_last = pipelines[code].follows_everything
    return {
        one.code
        for one in pipelines.values()
        if code in one.followed_by or (is_last and not one.follows_everything)
    }


def _find(pattern) -> Iterator[type[Pipeline]]:
    is_deep = ".**." in pattern
    root, separator, module = pattern.partition(".**." if is_deep else ".*.")
    if not separator or "*" in root + module:
        raise ValueError(
            f"'{pattern}' must look like 'myproject.*.pipelines' or 'myproject.**.pipelines'."
        )
    seen = set()
    walk = pkgutil.walk_packages if is_deep else pkgutil.iter_modules
    for package in walk(import_module(root).__path__, f"{root}."):
        path = f"{package.name}.{module}"
        if not package.ispkg or find_spec(path) is None:
            continue
        for value in vars(import_module(path)).values():
            # A base class without a code is not a pipeline by itself.
            if (
                isinstance(value, type)
                and issubclass(value, Pipeline)
                and hasattr(value, "code")
                and value not in seen
            ):
                seen.add(value)
                yield value


def get_pipeline(code: str) -> Pipeline:
    pipelines = get_pipelines()
    if code not in pipelines:
        raise LookupError(f"No pipeline '{code}' in DATA_BRIDGE_PIPELINES.")
    return pipelines[code]
