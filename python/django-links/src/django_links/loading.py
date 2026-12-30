"""Record links from an external source, and revise them when the source changes.

``LinkLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date

from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader

from .models import Kind, Link, Party, Source, value_problem


@dataclass(frozen=True)
class End:
    """A party, by the type and the key it has in the application that owns it."""

    kind: str
    key: str
    #: Only used to create it. A new label is not a revision of the links.
    label: str = field(default="", compare=False, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class LinkFact:
    """One link. ``kind`` is the code of an entry that already exists."""

    kind: str
    origin: End
    destination: End
    valid: TemporalRange
    #: In the unit of the kind. None if it has no unit.
    value: int | None = None
    code: str = ""
    title: str = ""
    evidence: str = ""
    # Not part of what the source says: a change here is not a revision of the link.
    published_on: date | None = field(default=None, metadata={"fingerprint": False})


class LinkLoader(VersionLoader):
    """Writes the links of the source whose code is ``source``, creating parties as needed."""

    model = Link

    def prepare(self, facts):
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.kinds = {kind.code: kind for kind in Kind.objects.all()}
        ends = {end: end for fact in facts.values() for end in (fact.origin, fact.destination)}
        known = {
            (kind, key): pk for kind, key, pk in Party.objects.values_list("kind", "key", "pk")
        }
        for end in ends:
            if (end.kind, end.key) not in known:
                party = Party.objects.create(
                    kind=end.kind, key=end.key, label=(end.label or end.key)[:300]
                )
                known[end.kind, end.key] = party.pk
        self.parties = known

    def version(self, fact):
        kind = self.kinds.get(fact.kind)
        if kind is None:
            raise ValueError(f"Unknown kind: {fact.kind}.")
        if (fact.value is None) == bool(kind.unit):
            raise ValueError(value_problem(kind.unit))
        if fact.value is not None and type(fact.value) is not int:
            raise TypeError(f"The value must be a whole number, not {fact.value!r}.")
        return Link(
            source_id=self.source_id,
            kind_id=kind.pk,
            origin_id=self.parties[fact.origin.kind, fact.origin.key],
            destination_id=self.parties[fact.destination.kind, fact.destination.key],
            valid=fact.valid,
            value=fact.value,
            code=fact.code,
            title=fact.title,
            evidence=fact.evidence,
            published_on=fact.published_on,
        )
