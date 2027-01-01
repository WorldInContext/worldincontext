"""Record what a parliament publishes, and revise it when the source changes.

``ParliamentLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import NamedTuple

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.db.models import ProtectedError
from django_temporal_core import TemporalError, TemporalRange
from django_temporal_core.loading import REVISED, explain

from . import models

_BATCH = 1000


class Person(NamedTuple):
    scheme: str
    code: str
    name: str = ""


class CastVote(NamedTuple):
    person: Person
    position: str
    #: Code of a group of the same legislature.
    group: str = ""
    by_proxy: bool = False
    intended: str = ""
    reason: str = ""


class GroupCount(NamedTuple):
    group: str
    position: str = ""
    members: int | None = None
    votes_for: int | None = None
    votes_against: int | None = None
    abstentions: int | None = None


class Item(NamedTuple):
    title: str
    #: Code of a text of the same chamber.
    text: str = ""


class Step(NamedTuple):
    happened_on: date
    title: str
    kind: str = models.TextStep.Kind.OTHER
    #: Who did it, such as the name of a chamber.
    body: str = ""
    stage: str = ""
    detail: str = ""
    url: str = ""


class Passage(NamedTuple):
    content: str
    speaker: str = ""
    person: Person | None = None
    heading: str = ""


class DeclaredInterest(NamedTuple):
    kind: str
    organization: str = ""
    activity: str = ""
    #: ISO 8601, as precise as the source is: 2022-05.
    starts: str = ""
    ends: str = ""


@dataclass(frozen=True, kw_only=True)
class PersonFact:
    """The name to show for someone whom other facts only give the code of."""

    scheme: str
    code: str
    name: str


@dataclass(frozen=True, kw_only=True)
class LegislatureFact:
    chamber: str
    code: str
    name: str
    starts_on: date | None = None
    ends_on: date | None = None


@dataclass(frozen=True, kw_only=True)
class GroupFact:
    chamber: str
    legislature: str
    code: str
    name: str
    short_name: str = ""
    color: str = ""
    #: From left to right, 1 for the leftmost one. None if it is not known.
    place: int | None = None
    starts_on: date | None = None
    ends_on: date | None = None


@dataclass(frozen=True, kw_only=True)
class TextFact:
    chamber: str
    code: str
    title: str
    kind: str = ""
    opened_on: date | None = None
    url: str = ""
    status: str = ""
    law_number: str = ""
    summary: str = ""
    document_url: str = ""
    #: ``url`` of the same text in another chamber, that follows it better. It is left out if no
    #: such text is recorded.
    same_as: str = ""
    #: In their order.
    steps: tuple[Step, ...] = ()


@dataclass(frozen=True, kw_only=True)
class StepsFact:
    """The last steps of a law that another source already records, such as when it applies.

    They come after those of the other source, that can change without losing them.
    """

    chamber: str
    law_number: str
    steps: tuple[Step, ...]


@dataclass(frozen=True, kw_only=True)
class SittingFact:
    chamber: str
    code: str
    starts_at: datetime
    kind: str = models.Sitting.Kind.PLENARY
    title: str = ""
    #: False when the source only gives the day: ``starts_at`` is then noon there.
    time_known: bool = True
    ends_at: datetime | None = None
    status: str = models.Sitting.Status.PLANNED
    room: str = ""
    url: str = ""
    agenda: tuple[Item, ...] = ()


@dataclass(frozen=True, kw_only=True)
class ReportFact:
    """The official report of a sitting that is already recorded, by this source or another."""

    chamber: str
    sitting: str
    passages: tuple[Passage, ...]


@dataclass(frozen=True, kw_only=True)
class BallotFact:
    """A sitting or a text that is not recorded is left out: the ballot matters more."""

    chamber: str
    legislature: str
    code: str
    held_on: date
    title: str
    outcome: str
    number: int | None = None
    kind: str = ""
    detail: str = models.Ballot.Detail.NONE
    sitting: str = ""
    text: str = ""
    #: The chamber that follows the text, when it is another one.
    text_chamber: str = ""
    votes_for: int | None = None
    votes_against: int | None = None
    abstentions: int | None = None
    required: int | None = None
    url: str = ""
    groups: tuple[GroupCount, ...] = ()
    votes: tuple[CastVote, ...] = ()


@dataclass(frozen=True, kw_only=True)
class DeclarationFact:
    """All that someone declared on a day: it replaces what they declared before."""

    person: Person
    code: str
    filed_on: date
    role: str = ""
    published_on: date | None = None
    url: str = ""
    interests: tuple[DeclaredInterest, ...] = ()


#: Position of the first step that comes from another source than the text.
_LAST_STEPS = 1001


class _Unknown(Exception):
    """The fact refers to something that does not exist."""


#: In the order in which facts refer to each other.
_ORDER = (
    PersonFact, LegislatureFact, GroupFact, TextFact, StepsFact, SittingFact, ReportFact,
    BallotFact, DeclarationFact,
)  # fmt: skip


class ParliamentLoader:
    """Writes the facts of the source whose code is ``source``. The chambers must exist."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = models.Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.chambers = dict(models.Chamber.objects.values_list("code", "pk"))
        self.found, self.people = {}, {}
        for key in changes.withdrawn:
            self._attempt(key, self._withdraw, targets[key])
        facts = [
            *((key, fact, None) for key, fact in changes.created.items()),
            *((key, fact, targets[key]) for key, fact in changes.updated.items()),
        ]
        facts.sort(key=lambda item: _ORDER.index(type(item[1])))
        self._add_people(fact for _, fact, _ in facts)
        for key, fact, target in facts:
            self._attempt(key, self._write, fact, target)
        return self.written, self.failures

    def _attempt(self, key, action, *arguments):
        """One fact that cannot be recorded must leave nothing behind, and not stop the others."""
        self.added = []
        try:
            with transaction.atomic():
                target = action(*arguments)
        except (_Unknown, DatabaseError, TemporalError, ValidationError, ValueError) as error:
            for codes, code in self.added:  # Rolled back too.
                del codes[code]
            self.failures[key] = explain(error)
        else:
            if target:
                self.written[key] = target

    def _write(self, fact, target):
        name = type(fact).__name__.removesuffix("Fact").lower()
        return f"{name}:{getattr(self, f'_write_{name}')(fact, target)}"

    def _withdraw(self, target):
        name, _, pk = target.partition(":")
        if name == "ballot":
            self._current_ballot(target).retract()
        elif name == "declaration":
            models.Declaration.objects.filter(pk=pk).delete()
        elif name == "steps":
            models.TextStep.objects.filter(text=pk, source=self.source_id).delete()
        elif name == "report":
            models.Speech.objects.filter(sitting=pk).delete()
        elif name == "text" and not models.Text.objects.filter(pk=pk, source=self.source_id):
            pass  # Another source follows it now, such as the one of the next legislature.
        elif name in ("person", "group", "text", "legislature", "sitting"):
            self.found.clear()
            model = models.Participant if name == "person" else getattr(models, name.title())
            try:
                model.objects.filter(pk=pk).delete()
            except ProtectedError:
                raise ValueError("No longer in the source, but other facts refer to it.") from None

    # What facts refer to

    def _chamber(self, code):
        if code not in self.chambers:
            raise _Unknown(f"Unknown chamber: {code}")
        return self.chambers[code]

    def _codes(self, model, **scope):
        """Primary keys by code, read once: a query per fact would be slow on a growing table."""
        key = (model, *scope.items())
        if key not in self.found:
            self.found[key] = dict(model.objects.filter(**scope).values_list("code", "pk"))
        return self.found[key]

    def _find(self, model, code, **scope):
        return self._codes(model, **scope).get(code)

    def _need(self, model, code, **scope):
        pk = self._find(model, code, **scope)
        if pk is None:
            raise _Unknown(f"Unknown {model._meta.verbose_name}: {code}")
        return pk

    def _optional(self, model, code, chamber):
        return self._find(model, code, chamber_id=chamber) if code else None

    def _add_people(self, facts):
        """Create the people that the facts name. The latest name replaces the former one."""
        named = {}
        for fact in facts:
            if isinstance(fact, PersonFact):
                people = [fact]
            elif isinstance(fact, DeclarationFact):
                people = [fact.person]
            else:
                items = (*getattr(fact, "votes", ()), *getattr(fact, "passages", ()))
                people = [item.person for item in items]
            for person in filter(None, people):
                if person.name or (person.scheme, person.code) not in named:
                    named[person.scheme, person.code] = person.name[:200]
        known = {}
        for scheme in {scheme for scheme, _ in named}:
            for person in models.Participant.objects.filter(scheme=scheme):
                known[scheme, person.code] = person
        created, renamed = [], []
        for (scheme, code), name in named.items():
            person = known.get((scheme, code))
            if person is None:
                created.append(models.Participant(scheme=scheme, code=code, name=name or code))
            elif name and person.name != name:
                person.name = name
                renamed.append(person)
        models.Participant.objects.bulk_create(created, batch_size=_BATCH)
        for person in renamed:
            person.save()
        for scheme in {scheme for scheme, _ in named}:
            rows = models.Participant.objects.filter(scheme=scheme).values_list("code", "pk")
            self.people |= {(scheme, code): pk for code, pk in rows}

    # One method per kind of fact, that returns the primary key of what it wrote

    def _save(self, model, code, scope, values):
        codes = self._codes(model, **scope)
        row = model.objects.get(pk=codes[code]) if code in codes else model(code=code, **scope)
        for name, value in values.items():
            setattr(row, name, value)
        row.save()
        if code not in codes:
            codes[code] = row.pk
            self.added.append((codes, code))
        return row.pk

    def _write_person(self, fact, _):
        return self.people[fact.scheme, fact.code]  # See ``_add_people``.

    def _write_legislature(self, fact, _):
        return self._save(
            models.Legislature,
            fact.code,
            {"chamber_id": self._chamber(fact.chamber)},
            {"name": fact.name, "starts_on": fact.starts_on, "ends_on": fact.ends_on},
        )

    def _legislature(self, fact):
        return self._need(
            models.Legislature, fact.legislature, chamber_id=self._chamber(fact.chamber)
        )

    def _write_group(self, fact, _):
        names = ("name", "short_name", "color", "place", "starts_on", "ends_on")
        return self._save(
            models.Group,
            fact.code,
            {"legislature_id": self._legislature(fact)},
            {name: getattr(fact, name) for name in names},
        )

    def _write_text(self, fact, _):
        chamber = self._chamber(fact.chamber)
        names = (
            "title", "kind", "opened_on", "url", "status", "law_number", "summary", "document_url",
        )  # fmt: skip
        text = self._save(
            models.Text,
            fact.code,
            {"chamber_id": chamber},
            {
                "source_id": self.source_id,
                "same_as_id": self._elsewhere(chamber).get(fact.same_as),
                **{name: getattr(fact, name) for name in names},
            },
        )
        # The text can come from another source than the last time: its steps leave with it.
        models.TextStep.objects.filter(text=text, position__lt=_LAST_STEPS).delete()
        self._replace_steps(text, fact.steps, 1)
        return text

    def _write_steps(self, fact, _):
        laws = models.Text.objects.filter(law_number=fact.law_number)
        text = laws.filter(chamber=self._chamber(fact.chamber)).values_list("pk", flat=True).first()
        if text is None or not fact.law_number:
            raise _Unknown(f"Unknown law: {fact.law_number}")
        self._replace_steps(text, fact.steps, _LAST_STEPS)
        return text

    def _replace_steps(self, text, steps, first):
        """Those of the other sources stay."""
        models.TextStep.objects.filter(text=text, source=self.source_id).delete()
        models.TextStep.objects.bulk_create(
            models.TextStep(
                text_id=text, source_id=self.source_id, position=position, **step._asdict()
            )
            for position, step in enumerate(steps, first)
        )

    def _elsewhere(self, chamber):
        """The texts that the other chambers follow themselves, by address."""
        key = ("elsewhere", chamber)
        if key not in self.found:
            texts = models.Text.objects.exclude(chamber=chamber).exclude(url="")
            self.found[key] = dict(texts.filter(same_as=None).values_list("url", "pk"))
        return self.found[key]

    def _write_sitting(self, fact, _):
        chamber = self._chamber(fact.chamber)
        names = ("kind", "title", "starts_at", "time_known", "ends_at", "status", "room", "url")
        sitting = self._save(
            models.Sitting,
            fact.code,
            {"chamber_id": chamber},
            {"source_id": self.source_id, **{name: getattr(fact, name) for name in names}},
        )
        models.AgendaItem.objects.filter(sitting=sitting).delete()
        models.AgendaItem.objects.bulk_create(
            models.AgendaItem(
                sitting_id=sitting,
                position=position,
                title=item.title,
                text_id=self._optional(models.Text, item.text, chamber),
            )
            for position, item in enumerate(fact.agenda, 1)
        )
        return sitting

    def _write_report(self, fact, _):
        sitting = self._need(models.Sitting, fact.sitting, chamber_id=self._chamber(fact.chamber))
        models.Speech.objects.filter(sitting=sitting).delete()
        models.Speech.objects.bulk_create(
            (
                models.Speech(
                    sitting_id=sitting,
                    position=position,
                    participant_id=passage.person and self.people[passage.person[:2]],
                    speaker=passage.speaker[:300],
                    heading=passage.heading,
                    content=passage.content,
                )
                for position, passage in enumerate(fact.passages, 1)
            ),
            batch_size=_BATCH,
        )
        return sitting

    def _write_declaration(self, fact, _):
        names = ("role", "filed_on", "published_on", "url")
        declaration, _ = models.Declaration.objects.update_or_create(
            source_id=self.source_id,
            code=fact.code,
            defaults={
                "participant_id": self.people[fact.person[:2]],
                **{name: getattr(fact, name) for name in names},
            },
        )
        models.Interest.objects.filter(declaration=declaration).delete()
        models.Interest.objects.bulk_create(
            models.Interest(declaration=declaration, position=position, **interest._asdict())
            for position, interest in enumerate(fact.interests, 1)
        )
        return declaration.pk

    def _current_ballot(self, target):
        ballot = models.Ballot.objects.get(pk=target.partition(":")[2])
        if ballot.known_to is not None:
            raise ValueError(REVISED)
        return ballot

    def _write_ballot(self, fact, target):
        chamber, legislature = self._chamber(fact.chamber), self._legislature(fact)
        groups = {
            code: self._need(models.Group, code, legislature_id=legislature)
            for code in {item.group for item in (*fact.groups, *fact.votes) if item.group}
        }
        names = (
            "code", "number", "title", "kind", "outcome", "detail",
            "votes_for", "votes_against", "abstentions", "required", "url",
        )  # fmt: skip
        ballot = models.Ballot(
            legislature_id=legislature,
            source_id=self.source_id,
            sitting_id=self._optional(models.Sitting, fact.sitting, chamber),
            text_id=self._optional(
                models.Text,
                fact.text,
                self._chamber(fact.text_chamber) if fact.text_chamber else chamber,
            ),
            valid=TemporalRange(fact.held_on, date.fromordinal(fact.held_on.toordinal() + 1)),
            **{name: getattr(fact, name) for name in names},
        )
        if target:
            former = self._current_ballot(target)
            ballot.record_id = former.record_id
            former.retract()
        ballot.save()
        models.GroupResult.objects.bulk_create(
            models.GroupResult(
                ballot=ballot, group_id=groups[item.group], **_without(item, "group")
            )
            for item in fact.groups
        )
        models.Vote.objects.bulk_create(
            (
                models.Vote(
                    ballot=ballot,
                    participant_id=self.people[vote.person[:2]],
                    group_id=groups.get(vote.group),
                    **_without(vote, "group", "person"),
                )
                for vote in fact.votes
            ),
            batch_size=_BATCH,
        )
        return ballot.pk


def _without(item, *names):
    return {name: value for name, value in item._asdict().items() if name not in names}
