"""Record events from an external source, and revise them when the source changes.

``EventLoader`` and ``PlaceLoader`` are sinks for django-data-bridge, but they only rely on the
shape of what they receive, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from .models import Category, Event, Place, Source

_REVISED = "Revised by hand since the last import: left as it is."
_ERRORS = (DatabaseError, TemporalError, ValidationError, TypeError, ValueError)


@dataclass(frozen=True, kw_only=True)
class EventFact:
    category: str
    title: str
    valid: TemporalRange
    #: Of the event in the source, and of the wider events that it belongs to.
    code: str = ""
    part_of: tuple[str, ...] = ()
    location: str = ""
    #: Scheme and code of each place. One that is not known yet is created, without a point.
    places: tuple[tuple[str, str], ...] = ()
    #: Leave out what the source does not give: it is not 0.
    deaths: int | None = None
    deaths_below: int | None = None
    citation: str = ""
    note: str = ""
    # Not part of what the source says: a change here is not a revision of the event.
    published_on: date | None = field(default=None, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class PlaceFact:
    """The name, the point and the size of a place, from a register."""

    scheme: str
    code: str
    name: str
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    area_km2: Decimal | None = None
    citation: str = field(default="", metadata={"fingerprint": False})


class PlaceLoader:
    """Fills the places. One that leaves the register stays: events still refer to it."""

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        written, failures = {}, {}
        for key, fact in {**changes.created, **changes.updated}.items():
            values = dict(vars(fact))
            identity = {name: values.pop(name) for name in ("scheme", "code")}
            try:
                with transaction.atomic():
                    Place.objects.update_or_create(**identity, defaults=values)
            except _ERRORS as error:
                failures[key] = _reason(error)
            else:
                written[key] = f"{fact.scheme}/{fact.code}"
        return written, failures


class EventLoader:
    """Writes the events of the source whose code is ``source``."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        source = Source.objects.get(code=self.source)
        categories = dict(Category.objects.values_list("code", "pk"))
        facts = {**changes.created, **changes.updated}
        self._add_places(facts.values())
        written, failures = {}, {}
        for key in [*facts, *changes.withdrawn]:
            fact = facts.get(key)
            try:
                with transaction.atomic():
                    former = None
                    if key not in changes.created:
                        former = Event.objects.get(pk=targets[key])
                        if former.known_to is not None:
                            failures[key] = _REVISED
                            continue
                        former.retract()
                    if fact is None:
                        continue
                    if fact.category not in categories:
                        raise ValueError(f"Unknown category: {fact.category}.")
                    event = _event(fact, source.pk, categories[fact.category])
                    if former:
                        event.record_id = former.record_id
                    event.save()
            except _ERRORS as error:
                # What was recorded stays true until something can replace it.
                failures[key] = _reason(error)
            else:
                written[key] = str(event.pk)
        return written, failures

    def _add_places(self, facts):
        known = set(Place.objects.values_list("scheme", "code"))
        wanted = {place for fact in facts for place in fact.places}
        Place.objects.bulk_create(
            Place(scheme=scheme, code=code) for scheme, code in sorted(wanted - known)
        )


def _event(fact, source_id, category_id):
    values = {name: value for name, value in vars(fact).items() if name != "category"}
    values["places"] = [{"scheme": scheme, "code": code} for scheme, code in fact.places]
    values["part_of"] = list(fact.part_of)
    return Event(source_id=source_id, category_id=category_id, **values)


def _reason(error):
    return "; ".join(getattr(error, "messages", None) or [str(error).strip()])
