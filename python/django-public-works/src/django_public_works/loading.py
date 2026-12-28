"""Record works from an external source, and revise them when the source changes.

``WorkLoader`` and ``PlaceLoader`` are sinks for django-data-bridge, but they only rely on the
shape of what they receive, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from . import contractors
from .amounts import Amount, as_json, problem
from .contractors import Contractor
from .models import AmountKind, Place, Source, Work

_BATCH = 500
_REVISED = "Revised by hand since the last import: left as it is."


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
            places, ["level", "name", "latitude", "longitude", "citation"], batch_size=_BATCH
        )

    def _write(self, rows, write, written, failures):
        for start in range(0, len(rows), _BATCH):
            for batch, error in _by_halves(rows[start : start + _BATCH], write):
                for key, place in batch:
                    if error:
                        failures[key] = str(error).strip()
                    else:
                        written[key] = f"{place.scheme}/{place.code}"


class WorkLoader:
    """Writes the works of the source whose code is ``source``."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.kinds = set(AmountKind.objects.values_list("code", flat=True))
        facts = {**changes.created, **changes.updated}
        self._find_places(facts.values())
        former = self._close(changes, targets)
        rows = []
        for key, fact in facts.items():
            if key in self.failures:
                continue
            amounts = as_json(fact.amounts)
            if reason := problem(amounts, self.kinds):
                self._fail(key, reason, former)
                continue
            chosen = contractors.as_json(getattr(fact, "contractors", ()))
            if reason := contractors.problem(chosen):
                self._fail(key, reason, former)
                continue
            work = self._work(fact, amounts, chosen)
            if key in former:
                work.record_id = former[key].record_id
            rows.append((key, work))
        for start in range(0, len(rows), _BATCH):
            for batch, error in _by_halves(rows[start : start + _BATCH], Work.objects.bulk_create):
                for key, work in batch:
                    if error:
                        self._fail(key, error, former)
                    else:
                        self.written[key] = str(work.pk)
        return self.written, self.failures

    def _find_places(self, facts):
        wanted = {(f.place.scheme, f.place.code): f.place for f in facts if f.place}
        known = set(Place.objects.values_list("scheme", "code"))
        missing = [place for identity, place in wanted.items() if identity not in known]
        Place.objects.bulk_create(
            [Place(scheme=p.scheme, code=p.code, level=p.level) for p in missing],
            batch_size=_BATCH,
        )
        self.places = {
            (scheme, code): pk for scheme, code, pk in Place.objects.values_list(
                "scheme", "code", "pk"
            )
        }  # fmt: skip

    def _work(self, fact, amounts, chosen):
        apart = ("place", "amounts", "contractors")
        values = {name: value for name, value in vars(fact).items() if name not in apart}
        place = fact.place and self.places[fact.place.scheme, fact.place.code]
        return Work(
            source_id=self.source_id, place_id=place, amounts=amounts, contractors=chosen, **values
        )

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former = {}
        keys = {int(targets[key]): key for key in [*changes.updated, *changes.withdrawn]}
        pks = list(keys)
        for start in range(0, len(pks), _BATCH):
            batch = pks[start : start + _BATCH]
            found = Work.objects.in_bulk(batch)
            for pk in batch:
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[keys[pk]] = _REVISED
                    continue
                version.retract()
                former[keys[pk]] = version
        return former

    def _fail(self, key, reason, former):
        self.failures[key] = "; ".join(getattr(reason, "messages", None) or [str(reason).strip()])
        if key in former:
            # What was recorded stays true until something can replace it.
            closed = former[key]
            restored = closed._derive(closed.valid, {"published_on": closed.published_on})
            restored.save()
            self.written[key] = str(restored.pk)


def _by_halves(rows, write):
    """Write ``rows``, pairs of a key and an object, and yield them with the error, if any.

    A batch that fails is halved until the culprits are alone.
    """
    if not rows:
        return
    try:
        with transaction.atomic():
            write([row for _, row in rows])
    except (DatabaseError, TemporalError, ValidationError, TypeError, ValueError) as error:
        if len(rows) == 1:
            yield rows, error
            return
        middle = len(rows) // 2
        yield from _by_halves(rows[:middle], write)
        yield from _by_halves(rows[middle:], write)
        return
    yield rows, None
