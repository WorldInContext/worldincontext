"""Record figures from an external source, and revise them when the source changes.

``ObservationLoader`` is a sink for django-data-bridge, but it only relies on the shape of what
it receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django_temporal_core import TemporalRange
from django_temporal_core.loading import BATCH, VersionLoader

from .models import (
    IndicatorDefinition,
    Observation,
    ObservationStatus,
    Series,
    Source,
    Subject,
    Unit,
)

#: What makes a series of a source.
_IDENTITY = ("indicator_id", "subject_id", "unit_id", "population", "dimensions_key")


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


class ObservationLoader(VersionLoader):
    """Writes the figures of the source whose code is ``source``, creating series as needed."""

    model = Observation

    def prepare(self, facts):
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.indicators = dict(IndicatorDefinition.objects.values_list("code", "pk"))
        self.units = dict(Unit.objects.values_list("code", "pk"))
        self._find_known(facts.values())

    def _find_known(self, facts):
        """Find all the subjects and series that exist at once: there can be 100,000 of them."""
        self.subjects, self.series, self.known_series = {}, {}, {}
        keys = {}
        for fact in facts:
            keys.setdefault(fact.subject_kind, set()).add(fact.subject_key)
        for kind, wanted in keys.items():
            wanted = sorted(wanted)
            for start in range(0, len(wanted), BATCH):
                found = Subject.objects.filter(kind=kind, key__in=wanted[start : start + BATCH])
                for key, pk in found.values_list("key", "pk"):
                    self.subjects[kind, key] = pk
        series = Series.objects.filter(source=self.source_id).order_by()
        for pk, *identity in series.values_list("pk", *_IDENTITY).iterator():
            self.known_series[tuple(identity)] = pk

    def version(self, fact):
        return Observation(
            series_id=self._series(fact),
            valid=fact.valid,
            value=fact.value,
            status=fact.status,
            published_on=fact.published_on,
        )

    def _series(self, fact):
        identity = (
            fact.indicator, fact.subject_kind, fact.subject_key,
            fact.unit, fact.population, fact.dimensions,
        )  # fmt: skip
        if identity not in self.series:
            for name, known in ((fact.indicator, self.indicators), (fact.unit, self.units)):
                if name not in known:
                    raise ValueError(f"Unknown indicator or unit: {name}")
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
