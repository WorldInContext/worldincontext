"""Record links from an external source, and revise them when the source changes.

``LinkLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from .models import Kind, Link, Party, Source, value_problem

_BATCH = 500
_REVISED = "Revised by hand since the last import: left as it is."
_ERRORS = (DatabaseError, TemporalError, ValidationError, TypeError, ValueError)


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


class LinkLoader:
    """Writes the links of the source whose code is ``source``, creating parties as needed."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.kinds = {kind.code: kind for kind in Kind.objects.all()}
        facts = {**changes.created, **changes.updated}
        self._find_parties(facts.values())
        former = self._close(changes, targets)
        rows = []
        for key, fact in facts.items():
            if key in self.failures:
                continue
            try:
                values = self._values(fact)
            except _ERRORS as error:
                self._fail(key, error, former)
                continue
            if key in former:
                values["record_id"] = former[key].record_id
            rows.append((key, values))
        for start in range(0, len(rows), _BATCH):
            self._insert(rows[start : start + _BATCH], former)
        return self.written, self.failures

    def _find_parties(self, facts):
        ends = {end: end for fact in facts for end in (fact.origin, fact.destination)}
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

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former = {}
        keys = {int(targets[key]): key for key in [*changes.updated, *changes.withdrawn]}
        pks = list(keys)
        for start in range(0, len(pks), _BATCH):
            batch = pks[start : start + _BATCH]
            found = Link.objects.in_bulk(batch)
            for pk in batch:
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[keys[pk]] = _REVISED
                    continue
                version.retract()
                former[keys[pk]] = version
        return former

    def _values(self, fact):
        kind = self.kinds.get(fact.kind)
        if kind is None:
            raise ValueError(f"Unknown kind: {fact.kind}.")
        if (fact.value is None) == bool(kind.unit):
            raise ValueError(value_problem(kind.unit))
        if fact.value is not None and type(fact.value) is not int:
            raise TypeError(f"The value must be a whole number, not {fact.value!r}.")
        return {
            "source_id": self.source_id,
            "kind_id": kind.pk,
            "origin_id": self.parties[fact.origin.kind, fact.origin.key],
            "destination_id": self.parties[fact.destination.kind, fact.destination.key],
            "valid": fact.valid,
            "value": fact.value,
            "code": fact.code,
            "title": fact.title,
            "evidence": fact.evidence,
            "published_on": fact.published_on,
        }

    def _insert(self, rows, former):
        try:
            with transaction.atomic():
                versions = [Link(**values) for _, values in rows]
                Link.objects.bulk_create(versions)
        except _ERRORS as error:
            if len(rows) == 1:
                self._fail(rows[0][0], error, former)
                return
            middle = len(rows) // 2  # Halve the batch until the culprits are alone.
            self._insert(rows[:middle], former)
            self._insert(rows[middle:], former)
            return
        for (key, _), version in zip(rows, versions, strict=True):
            self.written[key] = str(version.pk)

    def _fail(self, key, reason, former):
        self.failures[key] = "; ".join(getattr(reason, "messages", None) or [str(reason).strip()])
        if key in former:
            # What was recorded stays true until something can replace it.
            closed = former[key]
            names = ("source_id", "kind_id", "origin_id", "destination_id", "value", "code")
            restored = Link(
                record_id=closed.record_id,
                valid=closed.valid,
                published_on=closed.published_on,
                title=closed.title,
                evidence=closed.evidence,
                **{name: getattr(closed, name) for name in names},
            )
            restored.save()
            self.written[key] = str(restored.pk)
