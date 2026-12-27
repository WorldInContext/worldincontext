"""Record who held an office from an external source, and revise it when the source changes.

``TermLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.db.models import Q
from django_temporal_core import TemporalError, TemporalRange

from .models import IdentifierScheme, Office, Person, PersonCode, Role, Source, Term
from .names import name_words, same_name

_BATCH = 500
_REVISED = "Revised by hand since the last import: left as it is."


def _said_once():
    # Not part of what the source says: a change here is not a revision of the term.
    return field(default=None, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class TermFact:
    """One person in one office for a time.

    ``role`` and the schemes of ``codes`` are keys of entries that already exist. The person
    and the office are created if needed.
    """

    role: str
    subject_kind: str
    subject_key: str
    #: See ``Office.code``.
    office: str = ""
    is_shared: bool = False
    person: str
    given_name: str = ""
    family_name: str = ""
    #: Identifiers of the person, as pairs of scheme and code. Give one whenever the source has
    #: it, even its own: otherwise only the name tells people apart.
    codes: tuple[tuple[str, str], ...] = ()
    valid: TemporalRange
    title: str = ""
    constituency: str = ""
    end_reason: str = ""
    #: Name of the office, if it has to be created.
    office_name: str | None = _said_once()
    evidence: str | None = _said_once()
    published_on: object = _said_once()

    @classmethod
    def from_term(cls, term: Term, *, schemes=(), **changes):
        """The fact that a recorded term came from, to say it again with ``changes``.

        For a source that only lists who is in office now: someone who is no longer listed has
        left, and the term must be ended rather than withdrawn. ``schemes`` are those of the
        codes that this source gives.
        """
        codes = PersonCode.objects.filter(person=term.person_id, scheme__key__in=schemes)
        fact = cls(
            role=term.office.role.key,
            subject_kind=term.office.subject_kind,
            subject_key=term.office.subject_key,
            office=term.office.code,
            is_shared=term.office.is_shared,
            person=term.person.name,
            given_name=term.person.given_name,
            family_name=term.person.family_name,
            codes=tuple(codes.order_by("scheme__key", "code").values_list("scheme__key", "code")),
            valid=term.valid,
            title=term.title,
            constituency=term.constituency,
            end_reason=term.end_reason,
            office_name=term.office.name,
            evidence=term.evidence,
            published_on=term.published_on,
        )
        return replace(fact, **changes)


class _Unusable(Exception):
    """The fact refers to something that does not exist, or contradicts what is known."""


def _overlap(one: TemporalRange, other: TemporalRange):
    """Whether two periods may have a day in common."""

    def before(end, start):
        return end.latest and start.earliest and end.latest <= start.earliest

    return not before(one.end, other.start) and not before(other.end, one.start)


class TermLoader:
    """Writes the terms of the source whose code is ``source``.

    A person is recognised by a code first. Otherwise, it is the one with the same name who
    holds an office of the same role, for the same subject, at the same time.
    Two people of the same name are never merged on their name alone.
    """

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.roles = dict(Role.objects.values_list("key", "pk"))
        self.schemes = dict(IdentifierScheme.objects.values_list("key", "pk"))
        former = self._close(changes, targets)
        facts = [*changes.created.items(), *changes.updated.items()]
        facts = [(key, fact) for key, fact in facts if key not in self.failures]
        for start in range(0, len(facts), _BATCH):
            self._load(facts[start : start + _BATCH], former)
        return self.written, self.failures

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former = {}
        keys = {int(targets[key]): key for key in [*changes.updated, *changes.withdrawn]}
        pks = list(keys)
        for start in range(0, len(pks), _BATCH):
            batch = pks[start : start + _BATCH]
            found = Term.objects.in_bulk(batch)
            for pk in batch:
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[keys[pk]] = _REVISED
                    continue
                version.retract()
                former[keys[pk]] = version
        return former

    def _load(self, facts, former):
        offices = self._offices(fact for _, fact in facts if fact.role in self.roles)
        people = _People(facts, self.schemes)
        rows = []
        for key, fact in facts:
            try:
                if fact.role not in self.roles:
                    raise _Unusable(f"Unknown role: {fact.role}")
                known = former[key].person_id if key in former else None
                values = {
                    "person_id": people.find(fact, known),
                    "office_id": offices[_office(fact)].pk,
                    "source_id": self.source_id,
                    "valid": fact.valid,
                    "title": fact.title,
                    "constituency": fact.constituency,
                    "end_reason": fact.end_reason,
                    "evidence": fact.evidence or "",
                    "published_on": fact.published_on,
                }
            except _Unusable as error:
                self._fail(key, error, former)
                continue
            if key in former:
                values["record_id"] = former[key].record_id
            rows.append((key, values))
        people.save()
        self._insert(rows, former)

    def _offices(self, facts):
        """The offices of the facts by identity, created if needed."""
        wanted = {_office(fact): fact for fact in facts}
        found = self._known_offices(wanted)
        Office.objects.bulk_create(
            Office(
                role_id=self.roles[fact.role],
                subject_kind=fact.subject_kind,
                subject_key=fact.subject_key,
                code=fact.office,
                name=(fact.office_name or "")[:300],
                is_shared=fact.is_shared,
            )
            for identity, fact in wanted.items()
            if identity not in found
        )
        return self._known_offices(wanted)

    def _known_offices(self, wanted):
        subjects = {key for _, _, key, _ in wanted}
        offices = Office.objects.filter(subject_key__in=subjects).select_related("role")
        return {
            identity: office
            for office in offices
            if (identity := (office.role.key, office.subject_kind, office.subject_key, office.code))
            in wanted
        }

    def _insert(self, rows, former):
        if not rows:
            return
        try:
            with transaction.atomic():
                versions = [Term(**values) for _, values in rows]
                Term.objects.bulk_create(versions)
        except (DatabaseError, TemporalError, ValidationError, TypeError) as error:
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
            restored = closed._derive(closed.valid, {"published_on": closed.published_on})
            restored.save()
            self.written[key] = str(restored.pk)


def _office(fact):
    return fact.role, fact.subject_kind, fact.subject_key, fact.office


class _People:
    """Finds the people of a batch of facts, and creates the missing ones.

    It works with the row that stands for a person: see ``Person.same_as``.
    """

    def __init__(self, facts, schemes):
        self.schemes = schemes
        self.created, self.new_codes, self.merged = {}, [], {}
        codes = {code for _, fact in facts for _, code in fact.codes}
        subjects = {fact.subject_key for _, fact in facts}
        #: Those who hold offices, by role and subject: id, words of the name, period.
        self.holders = defaultdict(list)
        terms = Term.objects.current().filter(office__subject_key__in=subjects)
        for term in terms.select_related("person", "office__role"):
            holder = (_root(term.person), name_words(term.person.name), term.valid)
            office = term.office
            self.holders[office.role.key, office.subject_kind, office.subject_key].append(holder)
        ids = {holder[0] for holders in self.holders.values() for holder in holders}
        rows = PersonCode.objects.filter(
            Q(code__in=codes) | Q(person__in=ids) | Q(person__same_as__in=ids)
        )
        self.by_code, self.codes_of = {}, defaultdict(set)
        for row in rows.select_related("scheme", "person"):
            self._know(_root(row.person), (row.scheme.key, row.code))

    def _know(self, person, code):
        self.by_code[code] = person
        self.codes_of[person].add(code)

    def _now(self, person):
        """The row that stands for ``person`` after the merges of this batch."""
        while person in self.merged:
            person = self.merged[person]
        return person

    def find(self, fact, known=None):
        """The id of the person of ``fact``. ``known`` is the one it was recorded for before."""
        for scheme, _ in fact.codes:
            if scheme not in self.schemes:
                raise _Unusable(f"Unknown identifier scheme: {scheme}")
        words = name_words(fact.person)
        if not words:
            raise _Unusable("The person has no name.")
        coded = {self._now(self.by_code[code]) for code in fact.codes if code in self.by_code}
        if len(coded) > 1:
            raise _Unusable(f"The codes of {fact.person} belong to {len(coded)} different people.")
        place = self.holders[fact.role, fact.subject_kind, fact.subject_key]
        alike = {
            self._now(person)
            for person, others, valid in place
            if same_name(words, others) and _overlap(valid, fact.valid)
        }
        alike = {person for person in alike if not self._contradicts(person, fact)} - coded
        twin = alike.pop() if len(alike) == 1 else None  # Several: the name proves nothing.
        if coded:
            (person,) = coded
            if twin and self._compatible(person, twin):
                self._merge(twin, person)
        elif twin:
            person = twin
        elif known and not self._contradicts(self._now(known), fact):
            person = self._now(known)
        else:
            person = self._create(fact)
        for code in fact.codes:
            if code not in self.by_code:
                self._know(person, code)
                self.new_codes.append((person, code))
        place.append((person, words, fact.valid))
        return person

    def _contradicts(self, person, fact):
        """Whether ``person`` has another code in a scheme of the fact: then it is someone else."""
        return not self._agree(self.codes_of[person], fact.codes)

    def _compatible(self, one, other):
        return self._agree(self.codes_of[one], self.codes_of[other])

    @staticmethod
    def _agree(some, others):
        known = defaultdict(set)
        for scheme, code in some:
            known[scheme].add(code)
        return all(scheme not in known or code in known[scheme] for scheme, code in others)

    def _create(self, fact):
        person = Person(
            name=fact.person[:300],
            given_name=fact.given_name[:150],
            family_name=fact.family_name[:150],
        )
        self.created[person.pk] = person
        return person.pk

    def _merge(self, person, into):
        self.merged[person] = into
        self.codes_of[into] |= self.codes_of[person]

    def save(self):
        Person.objects.bulk_create(self.created.values())
        PersonCode.objects.bulk_create(
            PersonCode(person_id=person, scheme_id=self.schemes[scheme], code=code)
            for person, (scheme, code) in self.new_codes
        )
        for person, into in self.merged.items():
            rows = Person.objects.in_bulk([person, self._now(into)])
            rows[person].merge_into(rows[self._now(into)])


def _root(person):
    return person.same_as_id or person.pk
