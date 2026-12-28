"""Record figures from an external source, and revise them when the source changes.

``ObservationLoader`` is a sink for django-data-bridge, but it only relies on the shape of what
it receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from .models import (
    IndicatorDefinition,
    Observation,
    ObservationStatus,
    Series,
    Source,
    Subject,
    Unit,
)

_BATCH = 500
#: What makes a series of a source.
_IDENTITY = ("indicator_id", "subject_id", "unit_id", "population", "dimensions_key")
_REVISED = "Revised by hand since the last import: left as it is."


def _said_once():
    # Not part of what the source says: a change here is not a revision of the figure.
    return field(default=None, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class ObservationFact:
    """One figure. ``indicator`` and ``unit`` are the codes of entries that already exist."""

    indicator: str
    subject_kind: str
    subject_key: str
    unit: str
    valid: TemporalRange
    value: Decimal | None
    status: str = ObservationStatus.REPORTED
    population: str = ""
    #: Pairs of codes, from dimension to value.
    dimensions: tuple[tuple[str, str], ...] = ()
    #: Label of the subject, if it has to be created.
    label: str | None = _said_once()
    published_on: object = _said_once()


class _Unknown(Exception):
    """The fact refers to something that does not exist."""


class ObservationLoader:
    """Writes the figures of the source whose code is ``source``, creating series as needed."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.indicators = dict(IndicatorDefinition.objects.values_list("code", "pk"))
        self.units = dict(Unit.objects.values_list("code", "pk"))
        self._find_known([*changes.created.values(), *changes.updated.values()])
        former = self._close(changes, targets)
        rows = []
        for key, fact in [*changes.created.items(), *changes.updated.items()]:
            if key in self.failures:
                continue
            try:
                values = self._values(fact)
            except (_Unknown, ValidationError) as error:
                self._fail(key, error, former)
                continue
            if key in former:
                values["record_id"] = former[key].record_id
            rows.append((key, values))
        for start in range(0, len(rows), _BATCH):
            self._insert(rows[start : start + _BATCH], former)
        return self.written, self.failures

    def _find_known(self, facts):
        """Find all the subjects and series that exist at once: there can be 100,000 of them."""
        self.subjects, self.series, self.known_series = {}, {}, {}
        keys = {}
        for fact in facts:
            keys.setdefault(fact.subject_kind, set()).add(fact.subject_key)
        for kind, wanted in keys.items():
            wanted = sorted(wanted)
            for start in range(0, len(wanted), _BATCH):
                found = Subject.objects.filter(kind=kind, key__in=wanted[start : start + _BATCH])
                for key, pk in found.values_list("key", "pk"):
                    self.subjects[kind, key] = pk
        series = Series.objects.filter(source=self.source_id).order_by()
        for pk, *identity in series.values_list("pk", *_IDENTITY).iterator():
            self.known_series[tuple(identity)] = pk

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former = {}
        keys = {int(targets[key]): key for key in [*changes.updated, *changes.withdrawn]}
        pks = list(keys)
        for start in range(0, len(pks), _BATCH):
            batch = pks[start : start + _BATCH]
            found = Observation.objects.in_bulk(batch)
            for pk in batch:
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[keys[pk]] = _REVISED
                    continue
                version.retract()
                former[keys[pk]] = version
        return former

    def _values(self, fact):
        return {
            "series_id": self._series(fact),
            "valid": fact.valid,
            "value": fact.value,
            "status": fact.status,
            "published_on": fact.published_on,
        }

    def _series(self, fact):
        identity = (
            fact.indicator, fact.subject_kind, fact.subject_key,
            fact.unit, fact.population, fact.dimensions,
        )  # fmt: skip
        if identity not in self.series:
            for name, known in ((fact.indicator, self.indicators), (fact.unit, self.units)):
                if name not in known:
                    raise _Unknown(f"Unknown indicator or unit: {name}")
            series = Series(
                indicator_id=self.indicators[fact.indicator],
                subject_id=self._subject(fact),
                source_id=self.source_id,
                unit_id=self.units[fact.unit],
                population=fact.population,
                dimensions=dict(fact.dimensions),
            )
            series.clean()  # Computes the key of the dimensions.
            known = self.known_series.get(tuple(getattr(series, name) for name in _IDENTITY))
            if known is None:
                series.save()
            self.series[identity] = known or series.pk
        return self.series[identity]

    def _subject(self, fact):
        subject = (fact.subject_kind, fact.subject_key)
        if subject not in self.subjects:
            label = (fact.label or fact.subject_key)[:200]
            found, _ = Subject.objects.get_or_create(
                kind=subject[0], key=subject[1], defaults={"label": label}
            )
            self.subjects[subject] = found.pk
        return self.subjects[subject]

    def _insert(self, rows, former):
        try:
            with transaction.atomic():
                versions = [Observation(**values) for _, values in rows]
                Observation.objects.bulk_create(versions)
        except (DatabaseError, TemporalError, ValidationError, TypeError) as error:
            if len(rows) == 1:
                self._fail(rows[0][0], error, former)
                return
            middle = len(rows) // 2  # Halve the batch until the culprits are alone.
            self._insert(rows[:middle], former)
            self._insert(rows[middle:], former)
            return
        for (key, _), version in zip(rows, versions, strict=True):
            self.written[key] = str(version.pk)

    def _fail(self, key, reason, former):
        self.failures[key] = "; ".join(getattr(reason, "messages", None) or [str(reason).strip()])
        if key in former:
            # What was recorded stays true until something can replace it.
            closed = former[key]
            restored = Observation(
                record_id=closed.record_id,
                series_id=closed.series_id,
                valid=closed.valid,
                value=closed.value,
                status=closed.status,
                method_id=closed.method_id,
                published_on=closed.published_on,
            )
            restored.save()
            self.written[key] = str(restored.pk)
