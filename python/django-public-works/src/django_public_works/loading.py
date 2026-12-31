"""Record works from an external source, and revise them when the source changes.

``WorkLoader`` and ``PlaceLoader`` are sinks for django-data-bridge, but they only rely on the
shape of what they receive, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django_temporal_core import TemporalRange
from django_temporal_core.loading import BATCH, VersionLoader, by_halves

from . import contractors
from .amounts import Amount, as_json, problem
from .contractors import Contractor
from .models import AmountKind, Nature, Place, Work


@dataclass(frozen=True, kw_only=True)
class PlaceRef:
    """The place of works, by its code. It is created if it is not known yet, without a point."""

    scheme: str
    code: str
    level: str


@dataclass(frozen=True, kw_only=True)
class WorkFact:
    title: str
    valid: TemporalRange
    place: PlaceRef | None = None
    reference: str = ""
    owner_name: str = ""
    owner_scheme: str = ""
    owner_code: str = ""
    program: str = ""
    category_scheme: str = ""
    category_code: str = ""
    #: Leave out what the source does not give.
    amounts: tuple[Amount, ...] = ()
    # Not part of what the source says: a change here is not a revision of the works.
    published_on: date | None = field(default=None, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class AwardedWorkFact(WorkFact):
    """Works whose source says who does them.

    Apart from ``WorkFact``, so that the works recorded without it are not all revised.
    """

    contractors: tuple[Contractor, ...] = ()


@dataclass(frozen=True, kw_only=True)
class PlaceFact:
    """The name and the point of a place, from an official register."""

    scheme: str
    code: str
    level: str
    name: str
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    citation: str = field(default="", metadata={"fingerprint": False})


class PlaceLoader:
    """Fills the places. One that leaves the register stays: works still refer to it."""

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        facts = {**changes.created, **changes.updated}
        known = {(p.scheme, p.code): p for p in Place.objects.all()}
        rows = {}
        for key, fact in facts.items():
            place = known.get((fact.scheme, fact.code)) or Place(scheme=fact.scheme, code=fact.code)
            for name in ("level", "name", "latitude", "longitude", "citation"):
                setattr(place, name, getattr(fact, name))
            rows[key] = place
        written, failures = {}, {}
        new = {key: place for key, place in rows.items() if place._state.adding}
        former = {key: place for key, place in rows.items() if key not in new}
        self._write(list(new.items()), Place.objects.bulk_create, written, failures)
        self._write(list(former.items()), self._update, written, failures)
        return written, failures

    def _update(self, places):
        Place.objects.bulk_update(
            places, ["level", "name", "latitude", "longitude", "citation"], batch_size=BATCH
        )

    def _write(self, rows, write, written, failures):
        for start in range(0, len(rows), BATCH):
            for batch, error in by_halves(rows[start : start + BATCH], write):
                for key, place in batch:
                    if error:
                        failures[key] = str(error).strip()
                    else:
                        written[key] = f"{place.scheme}/{place.code}"


class WorkLoader(VersionLoader):
    """Writes the works of the source whose code is ``source``. They are all of one ``nature``."""

    model = Work

    def __init__(self, source, nature=Nature.WORKS):
        super().__init__(source)
        self.nature = nature

    def prepare(self, facts):
        self.kinds = set(AmountKind.objects.values_list("code", flat=True))
        wanted = {(f.place.scheme, f.place.code): f.place for f in facts.values() if f.place}
        known = set(Place.objects.values_list("scheme", "code"))
        missing = [place for identity, place in wanted.items() if identity not in known]
        Place.objects.bulk_create(
            [Place(scheme=p.scheme, code=p.code, level=p.level) for p in missing],
            batch_size=BATCH,
        )
        self.places = {
            (scheme, code): pk for scheme, code, pk in Place.objects.values_list(
                "scheme", "code", "pk"
            )
        }  # fmt: skip

    def version(self, fact):
        amounts = as_json(fact.amounts)
        chosen = contractors.as_json(getattr(fact, "contractors", ()))
        if reason := problem(amounts, self.kinds) or contractors.problem(chosen):
            raise ValueError(reason)
        apart = ("place", "amounts", "contractors")
        values = {name: value for name, value in vars(fact).items() if name not in apart}
        place = fact.place and self.places[fact.place.scheme, fact.place.code]
        return Work(
            source_id=self.source_id,
            nature=self.nature,
            place_id=place,
            amounts=amounts,
            contractors=chosen,
            **values,
        )
