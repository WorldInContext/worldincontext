"""Record events from an external source, and revise them when the source changes.

``EventLoader`` and ``PlaceLoader`` are sinks for django-data-bridge, but they only rely on the
shape of what they receive, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import transaction
from django_temporal_core import TemporalRange
from django_temporal_core.loading import ERRORS, VersionLoader, explain

from .models import Category, Event, Place, Source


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
            except ERRORS as error:
                failures[key] = explain(error)
            else:
                written[key] = f"{fact.scheme}/{fact.code}"
        return written, failures


class EventLoader(VersionLoader):
    """Writes the events of the source whose code is ``source``."""

    model = Event

    def prepare(self, facts):
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.categories = dict(Category.objects.values_list("code", "pk"))
        known = set(Place.objects.values_list("scheme", "code"))
        wanted = {place for fact in facts.values() for place in fact.places}
        Place.objects.bulk_create(
            Place(scheme=scheme, code=code) for scheme, code in sorted(wanted - known)
        )

    def version(self, fact):
        if fact.category not in self.categories:
            raise ValueError(f"Unknown category: {fact.category}.")
        values = {name: value for name, value in vars(fact).items() if name != "category"}
        values["places"] = [{"scheme": scheme, "code": code} for scheme, code in fact.places]
        values["part_of"] = list(fact.part_of)
        return Event(source_id=self.source_id, category_id=self.categories[fact.category], **values)
