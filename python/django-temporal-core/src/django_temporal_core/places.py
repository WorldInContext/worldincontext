"""Fill the places that the facts of any package refer to.

``PlaceLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from .loading import BATCH, by_halves, explain
from .models import Place


@dataclass(frozen=True, kw_only=True)
class PlaceRef:
    """A place, by its code in a register."""

    scheme: str
    code: str
    level: str = ""


@dataclass(frozen=True, kw_only=True)
class PlaceFact:
    """The name, the point and the size of a place, from a register."""

    scheme: str
    code: str
    name: str
    level: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    area_km2: Decimal | None = None
    citation: str = field(default="", metadata={"fingerprint": False})


_VALUES = ["name", "level", "latitude", "longitude", "area_km2", "citation"]


def _known(places):
    """Those of the registers of ``places``: another one can have many, for other facts."""
    return Place.objects.filter(scheme__in={place.scheme for place in places})


def find_or_add(places: Iterable[PlaceRef]) -> dict[tuple[str, str], int]:
    """The primary key of each place, by scheme and code. One that is not known yet is created,
    without a name or a point: ``PlaceLoader`` can fill it later."""
    wanted = {(place.scheme, place.code): place for place in places}
    known = set(_known(wanted.values()).values_list("scheme", "code"))
    missing = [place for identity, place in sorted(wanted.items()) if identity not in known]
    Place.objects.bulk_create([Place(**vars(place)) for place in missing], batch_size=BATCH)
    rows = _known(wanted.values()).values_list("scheme", "code", "pk")
    return {(scheme, code): pk for scheme, code, pk in rows}


class PlaceLoader:
    """Fills the places. One that leaves the register stays: facts still refer to it."""

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        facts = {**changes.created, **changes.updated}
        known = {(place.scheme, place.code): place for place in _known(facts.values())}
        added, changed = [], []
        for key, fact in facts.items():
            place = known.get((fact.scheme, fact.code))
            rows = changed if place else added
            place = place or Place()
            for name, value in vars(fact).items():
                setattr(place, name, value)
            rows.append((key, place))
        self.written, self.failures = {}, {}
        self._write(added, Place.objects.bulk_create)
        self._write(changed, lambda places: Place.objects.bulk_update(places, _VALUES))
        return self.written, self.failures

    def _write(self, rows, write):
        for start in range(0, len(rows), BATCH):
            for batch, error in by_halves(rows[start : start + BATCH], write):
                for key, place in batch:
                    if error:
                        self.failures[key] = explain(error)
                    else:
                        self.written[key] = f"{place.scheme}/{place.code}"
