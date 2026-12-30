"""Record infrastructures from an external source, and revise them when the source changes.

``InfrastructureLoader`` is a sink for django-data-bridge, but it only relies on the shape of what
it receives, so this package does not depend on it.
"""

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.contrib.gis.gdal import GDALException
from django.contrib.gis.geos import GEOSException, GEOSGeometry
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from .models import Category, Infrastructure, Source, problem

_BATCH = 500
_REVISED = "Revised by hand since the last import: left as it is."
_ERRORS = (
    DatabaseError, TemporalError, ValidationError, GDALException, GEOSException, TypeError,
    ValueError,
)  # fmt: skip


@dataclass(frozen=True, kw_only=True)
class InfrastructureFact:
    """One infrastructure. ``kind`` and ``category`` are the codes of entries that exist."""

    kind: str
    category: str
    #: A GeoJSON geometry, in longitude and latitude.
    shape: dict
    valid: TemporalRange
    #: Needed when the start is unknown: a day on which the source says that it was there.
    seen_on: date | None = None
    code: str = ""
    name: str = ""
    place: str = ""
    owner: str = ""
    #: In the unit of the kind. None if it is not known.
    size: Decimal | None = None
    rank: int = 1
    evidence: str = ""
    # Not part of what the source says: a change here is not a revision.
    published_on: date | None = field(default=None, metadata={"fingerprint": False})


class InfrastructureLoader:
    """Writes the infrastructures of the source whose code is ``source``."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.categories = {
            (category.kind.code, category.code): category
            for category in Category.objects.select_related("kind")
        }
        former = self._close(changes, targets)
        rows = []
        for key, fact in {**changes.created, **changes.updated}.items():
            if key in self.failures:
                continue
            try:
                version = self._version(fact)
            except _ERRORS as error:
                self._fail(key, error, former)
                continue
            if key in former:
                version.record_id = former[key].record_id
            rows.append((key, version))
        for start in range(0, len(rows), _BATCH):
            self._insert(rows[start : start + _BATCH], former)
        return self.written, self.failures

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former = {}
        keys = {int(targets[key]): key for key in [*changes.updated, *changes.withdrawn]}
        pks = list(keys)
        for start in range(0, len(pks), _BATCH):
            batch = pks[start : start + _BATCH]
            found = Infrastructure.objects.in_bulk(batch)
            for pk in batch:
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[keys[pk]] = _REVISED
                    continue
                version.retract()
                former[keys[pk]] = version
        return former

    def _version(self, fact):
        category = self.categories.get((fact.kind, fact.category))
        if category is None:
            raise ValueError(f"Unknown category: {fact.kind}/{fact.category}.")
        shape = GEOSGeometry(json.dumps(fact.shape), srid=4326)
        kind = category.kind
        if reason := problem(kind.is_line, kind.unit, shape.geom_type, fact.size):
            raise ValueError(reason)
        apart = ("kind", "category", "shape")
        values = {name: value for name, value in vars(fact).items() if name not in apart}
        return Infrastructure(
            source_id=self.source_id, category_id=category.pk, shape=shape, **values
        )

    def _insert(self, rows, former):
        try:
            with transaction.atomic():
                Infrastructure.objects.bulk_create([version for _, version in rows])
        except _ERRORS as error:
            if len(rows) == 1:
                self._fail(rows[0][0], error, former)
                return
            middle = len(rows) // 2  # Halve the batch until the culprits are alone.
            self._insert(rows[:middle], former)
            self._insert(rows[middle:], former)
            return
        for key, version in rows:
            self.written[key] = str(version.pk)

    def _fail(self, key, reason, former):
        self.failures[key] = "; ".join(getattr(reason, "messages", None) or [str(reason).strip()])
        if key in former:
            # What was recorded stays true until something can replace it.
            closed = former[key]
            restored = closed._derive(closed.valid, {"published_on": closed.published_on})
            restored.save()
            self.written[key] = str(restored.pk)
