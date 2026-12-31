"""Record events from an external source, and revise them when the source changes.

``EventLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date

from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader
from django_temporal_core.places import PlaceRef, find_or_add

from .models import Category, Event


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


class EventLoader(VersionLoader):
    """Writes the events of the source whose code is ``source``."""

    model = Event

    def prepare(self, facts):
        self.categories = dict(Category.objects.values_list("code", "pk"))
        find_or_add(
            PlaceRef(scheme=scheme, code=code)
            for fact in facts.values()
            for scheme, code in fact.places
        )

    def version(self, fact):
        if fact.category not in self.categories:
            raise ValueError(f"Unknown category: {fact.category}.")
        values = {name: value for name, value in vars(fact).items() if name != "category"}
        values["places"] = [{"scheme": scheme, "code": code} for scheme, code in fact.places]
        values["part_of"] = list(fact.part_of)
        return Event(source_id=self.source_id, category_id=self.categories[fact.category], **values)
