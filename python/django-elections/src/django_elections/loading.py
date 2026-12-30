"""Record elections and their results from an external source, and revise them when it changes.

``ElectionLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from .models import Affiliation, Choice, Election, Result, Source
from .votes import as_json, problem

_BATCH = 500
_REVISED = "Revised by hand since the last import: left as it is."
_NUMBERS = ("registered", "voters", "blank", "spoiled", "expressed")


@dataclass(frozen=True, kw_only=True)
class AffiliationRef:
    """A party, by its code. It is created if it is not known yet, and then left as it is."""

    scheme: str
    code: str
    name: str
    color: str = field(default="", metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class ChoiceFact:
    code: str
    name: str
    affiliation: AffiliationRef | None = None


@dataclass(frozen=True, kw_only=True)
class ElectionFact:
    """An election and what one can vote for in it, to give before its results."""

    code: str
    kind: str
    name: str
    held_on: date
    choices: tuple[ChoiceFact, ...]
    round: int | None = None
    question: str = ""
    place_kind: str = ""
    place_key: str = ""
    note: str = ""


@dataclass(frozen=True, kw_only=True)
class ResultFact:
    """The result of the election whose code is ``election`` in a place."""

    election: str
    place_kind: str
    place_key: str
    label: str
    #: Number of votes by code of choice.
    votes: dict[str, int]
    # Leave out what the source does not give.
    registered: int | None = None
    voters: int | None = None
    blank: int | None = None
    spoiled: int | None = None
    expressed: int | None = None
    # Not part of what the source says: a change here is not a revision of the result.
    published_on: date | None = field(default=None, metadata={"fingerprint": False})


class ElectionLoader:
    """Writes the elections of the source whose code is ``source``, and their results.

    An election that the source withdraws stays, without results: readers no longer see it.
    """

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        facts = {**changes.created, **changes.updated}
        elections = {key: f for key, f in facts.items() if isinstance(f, ElectionFact)}
        for key, fact in elections.items():
            self._save_election(key, fact)
        self._find_elections()
        former = self._close(changes, targets, elections)
        rows = []
        for key, fact in facts.items():
            if key in elections or key in self.failures:
                continue
            if fact.election not in self.elections:
                self._fail(key, f"Unknown election: {fact.election}", former)
                continue
            election, held_on, known = self.elections[fact.election]
            votes = as_json(fact.votes)
            if reason := problem(votes, known):
                self._fail(key, reason, former)
                continue
            result = Result(
                election_id=election,
                place_kind=fact.place_kind,
                place_key=fact.place_key,
                label=fact.label[:200],
                votes=votes,
                valid=TemporalRange(held_on, date.fromordinal(held_on.toordinal() + 1)),
                published_on=fact.published_on,
                **{name: getattr(fact, name) for name in _NUMBERS},
            )
            if key in former:
                result.record_id = former[key].record_id
            rows.append((key, result))
        for start in range(0, len(rows), _BATCH):
            for batch, error in _by_halves(rows[start : start + _BATCH]):
                for key, result in batch:
                    if error:
                        self._fail(key, error, former)
                    else:
                        self.written[key] = f"result/{result.pk}"
        return self.written, self.failures

    def _save_election(self, key, fact):
        values = {name: value for name, value in vars(fact).items() if name != "choices"}
        try:
            with transaction.atomic():
                known = Election.objects.filter(code=fact.code).first()
                if known and known.source_id != self.source_id:
                    raise ValueError(f"Another source gives the election {fact.code}.")
                if known and known.held_on != fact.held_on and known.results.current().exists():
                    raise ValueError("The day of an election that has results cannot change.")
                election, _ = Election.objects.update_or_create(
                    code=fact.code, defaults={**values, "source_id": self.source_id}
                )
                for choice in fact.choices:
                    Choice.objects.update_or_create(
                        election=election,
                        code=choice.code,
                        defaults={
                            "name": choice.name,
                            "affiliation": _affiliation(choice.affiliation),
                        },
                    )
        except (DatabaseError, ValidationError, TypeError, ValueError) as error:
            self.failures[key] = str(error).strip()
        else:
            self.written[key] = f"election/{election.pk}"

    def _find_elections(self):
        found = Election.objects.filter(source_id=self.source_id).prefetch_related("choices")
        self.elections = {
            one.code: (one.pk, one.held_on, {choice.code for choice in one.choices.all()})
            for one in found
        }

    def _close(self, changes, targets, elections):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former, keys = {}, {}
        for key in [*changes.updated, *changes.withdrawn]:
            kind, _, pk = targets[key].partition("/")
            if key not in elections and kind == "result":
                keys[int(pk)] = key
        pks = list(keys)
        for start in range(0, len(pks), _BATCH):
            batch = pks[start : start + _BATCH]
            found = Result.objects.in_bulk(batch)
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
            self.written[key] = f"result/{restored.pk}"


def _affiliation(ref):
    if ref is None:
        return None
    found, _ = Affiliation.objects.get_or_create(
        scheme=ref.scheme, code=ref.code, defaults={"name": ref.name, "color": ref.color}
    )
    return found


def _by_halves(rows):
    """Write ``rows``, pairs of a key and a result, and yield them with the error, if any.

    A batch that fails is halved until the culprits are alone.
    """
    try:
        with transaction.atomic():
            Result.objects.bulk_create([row for _, row in rows])
    except (DatabaseError, TemporalError, ValidationError, TypeError, ValueError) as error:
        if len(rows) == 1:
            yield rows, error
            return
        middle = len(rows) // 2
        yield from _by_halves(rows[:middle])
        yield from _by_halves(rows[middle:])
        return
    yield rows, None
