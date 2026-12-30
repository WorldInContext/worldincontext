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
from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader

from .models import Category, Infrastructure, Source, problem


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


class InfrastructureLoader(VersionLoader):
    """Writes the infrastructures of the source whose code is ``source``."""

    model = Infrastructure
    errors = (*VersionLoader.errors, GDALException, GEOSException)

    def prepare(self, facts):
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.categories = {
            (category.kind.code, category.code): category
            for category in Category.objects.select_related("kind")
        }

    def version(self, fact):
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
