"""Record elections and their results from an external source, and revise them when it changes.

``ElectionLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader

from .models import Affiliation, Choice, Election, Result, Source
from .votes import as_json, problem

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


class ElectionLoader(VersionLoader):
    """Writes the elections of the source whose code is ``source``, and their results.

    An election that the source withdraws stays, without results: readers no longer see it.
    """

    model = Result

    def prepare(self, facts):
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        for key, fact in facts.items():
            if isinstance(fact, ElectionFact):
                self._save_election(key, fact)
        found = Election.objects.filter(source_id=self.source_id).prefetch_related("choices")
        self.elections = {
            one.code: (one.pk, one.held_on, {choice.code for choice in one.choices.all()})
            for one in found
        }

    def close_targets(self, targets):
        results = {key: target for key, target in targets.items() if target.startswith("result/")}
        super().close_targets(
            {key: target.removeprefix("result/") for key, target in results.items()}
        )

    def add(self, facts):
        super().add({key: fact for key, fact in facts.items() if isinstance(fact, ResultFact)})

    def target(self, version):
        return f"result/{version.pk}"

    def version(self, fact):
        if fact.election not in self.elections:
            raise ValueError(f"Unknown election: {fact.election}")
        election, held_on, known = self.elections[fact.election]
        votes = as_json(fact.votes)
        if reason := problem(votes, known):
            raise ValueError(reason)
        return Result(
            election_id=election,
            place_kind=fact.place_kind,
            place_key=fact.place_key,
            label=fact.label[:200],
            votes=votes,
            valid=TemporalRange(held_on, date.fromordinal(held_on.toordinal() + 1)),
            published_on=fact.published_on,
            **{name: getattr(fact, name) for name in _NUMBERS},
        )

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


def _affiliation(ref):
    if ref is None:
        return None
    found, _ = Affiliation.objects.get_or_create(
        scheme=ref.scheme, code=ref.code, defaults={"name": ref.name, "color": ref.color}
    )
    return found
