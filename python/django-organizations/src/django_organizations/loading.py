"""Record facts from an external source, and revise them when the source changes.

``OrganizationLoader`` is a sink for django-data-bridge, but it only relies on the shape of what
it receives, so this package does not depend on it.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import batched

from django.db import DatabaseError, transaction
from django.db.models import Q
from django_temporal_core import TemporalError, TemporalRange

from . import models

_BATCH = 500


def _source():
    # A new edition of a source that says the same thing is not a change.
    return field(metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class OrganizationFact:
    """An organization that the source identifies. Other facts refer to it by its key.

    ``codes`` are its identifiers, as pairs of a scheme and a code, the most reliable first. An
    organization of another source that has one of them is the same organization.
    """

    label: str
    codes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, kw_only=True)
class CodeFact:
    organization: str
    scheme: str
    code: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class LifespanFact:
    organization: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class StatementFact:
    organization: str
    property: str
    value: str
    label: str = ""
    number: Decimal | None = None
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class SiteFact:
    organization: str
    kind: str
    country: str = ""
    place: str = ""
    place_code: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    is_approximate: bool = False
    valid: TemporalRange
    source: str = _source()


_MODELS = {
    CodeFact: models.Code,
    LifespanFact: models.Lifespan,
    StatementFact: models.Statement,
    SiteFact: models.Site,
}
_VERSIONED = {model._meta.model_name: model for model in _MODELS.values()}
_ORGANIZATION = models.Organization._meta.model_name
#: Fields given by the key of a vocabulary entry.
_VOCABULARY = {"scheme": models.CodeScheme, "property": models.Property, "kind": models.SiteKind}
_REVISED = "Revised by hand since the last import: left as it is."


class _Unknown(Exception):
    """The fact refers to something that does not exist."""


class OrganizationLoader:
    """Writes the facts of one source. ``origin`` identifies the source for good."""

    def __init__(self, origin: str):
        self.origin = origin
        self.namespace = uuid.uuid5(uuid.NAMESPACE_URL, f"django-organizations:{origin}")

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.vocabulary = {
            name: dict(model.objects.values_list("key", "pk"))
            for name, model in _VOCABULARY.items()
        }
        self.organizations = {
            key: uuid.UUID(target.partition(":")[2])
            for key, target in targets.items()
            if target.startswith(f"{_ORGANIZATION}:")
        }
        #: The organizations that were found to be another one.
        self.aliases = dict(
            models.Organization.objects.filter(same_as__isnull=False).values_list("pk", "same_as")
        )
        self._add_organizations(changes)
        former = self._close(changes, targets)
        self._add_versions(changes, former)
        return self.written, self.failures

    def _add_organizations(self, changes):
        facts = {k: f for k, f in changes.created.items() if isinstance(f, OrganizationFact)}
        holders = self._holders(facts.values())
        # An identity that was withdrawn and comes back keeps its identifier.
        ids = {key: uuid.uuid5(self.namespace, key) for key in facts}
        known = set()
        for batch in batched(ids.values(), _BATCH):
            known.update(
                models.Organization.objects.filter(pk__in=batch).values_list("pk", flat=True)
            )
        mine, new = {self._root(pk) for pk in self.organizations.values()}, []
        for key, fact in facts.items():
            pk = ids[key]
            if pk not in known:
                twin = self._twin(fact, holders, mine)
                if twin is None:
                    new.append(models.Organization(pk=pk, label=fact.label[:300]))
                else:
                    pk = twin
            mine.add(self._root(pk))
            self.organizations[key] = pk
            self.written[key] = f"{_ORGANIZATION}:{pk}"
        models.Organization.objects.bulk_create(new, batch_size=_BATCH)
        for key, fact in changes.updated.items():
            if isinstance(fact, OrganizationFact):
                facts[key] = fact
                self.written[key] = f"{_ORGANIZATION}:{self.organizations[key]}"
        self._join(facts, mine)

    def _root(self, pk):
        return self.aliases.get(pk, pk)

    def _join(self, facts, mine):
        """Link the organizations that an entry with several codes shows to be the same.

        Never two that one source tells apart. Nothing is deleted, so a link can be undone.
        """
        holders = self._holders(facts.values())
        for key, fact in facts.items():
            root = self._root(self.organizations[key])
            for code in fact.codes:
                found = {self._root(pk) for pk in holders.get(code, ())} - {root}
                if len(found) != 1 or found & mine:
                    continue
                other = found.pop()
                if self._origins(root) & self._origins(other):
                    continue
                group = Q(pk=other) | Q(same_as=other)
                members = list(models.Organization.objects.filter(group))
                for member in members:
                    member.same_as_id = root
                    member.save()
                    self.aliases[member.pk] = root

    @staticmethod
    def _origins(root):
        codes = models.Code.objects.current()
        group = Q(organization=root) | Q(organization__same_as=root)
        return set(codes.filter(group).values_list("origin", flat=True))

    def _holders(self, facts):
        """The organizations that other sources know by the codes of ``facts``."""
        wanted = defaultdict(set)
        for fact in facts:
            for scheme, code in fact.codes:
                wanted[scheme].add(code)
        holders = defaultdict(set)
        for scheme, codes in wanted.items():
            for batch in batched(sorted(codes), _BATCH):
                rows = models.Code.objects.current().filter(scheme__key=scheme, code__in=batch)
                rows = rows.exclude(origin=self.origin)
                for code, pk in rows.values_list("code", "organization_id"):
                    holders[scheme, code].add(self._root(pk))
        return holders

    @staticmethod
    def _twin(fact, holders, mine):
        """The organization of other sources with the same code, or None if it is not clear.

        One already matched with something else in this source is not a twin.
        """
        for code in fact.codes:
            if found := holders.get(code):
                found = found - mine
                return found.pop() if len(found) == 1 else None
        return None

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former, by_model = {}, defaultdict(dict)
        for key in [*changes.updated, *changes.withdrawn]:
            name, _, pk = targets[key].partition(":")
            if name != _ORGANIZATION:  # An identity outlives its facts.
                by_model[name][int(pk)] = key
        for name, keys in by_model.items():
            for batch in batched(keys, _BATCH):
                found = _VERSIONED[name].objects.in_bulk(batch)
                for pk in batch:
                    version = found.get(pk)
                    if version is None or version.known_to is not None:
                        self.failures[keys[pk]] = _REVISED
                        continue
                    version.retract()
                    former[keys[pk]] = version
        return former

    def _add_versions(self, changes, former):
        by_model = defaultdict(list)
        for key, fact in [*changes.created.items(), *changes.updated.items()]:
            if key in self.failures or isinstance(fact, OrganizationFact):
                continue
            try:
                values = self._values(fact)
            except _Unknown as error:
                self._fail(key, error, former)
                continue
            if key in former:
                values["record_id"] = former[key].record_id
            by_model[_MODELS[type(fact)]].append((key, values))
        for model, rows in by_model.items():
            for batch in batched(rows, _BATCH):
                self._insert(model, batch, former)

    def _values(self, fact):
        values = {"origin": self.origin}
        for name, value in vars(fact).items():
            if name == "organization":
                if value not in self.organizations:
                    raise _Unknown(f"Unknown organization: {value}")
                values["organization_id"] = self.organizations[value]
            elif name in _VOCABULARY:
                if value not in self.vocabulary[name]:
                    raise _Unknown(f"Unknown {name}: {value}")
                values[f"{name}_id"] = self.vocabulary[name][value]
            else:
                values[name] = value
        return values

    def _insert(self, model, rows, former):
        try:
            with transaction.atomic():
                versions = [model(**values) for _, values in rows]
                model.objects.bulk_create(versions)
        except (DatabaseError, TemporalError) as error:
            if len(rows) == 1:
                self._fail(rows[0][0], error, former)
                return
            middle = len(rows) // 2  # Halve the batch until the culprits are alone.
            self._insert(model, rows[:middle], former)
            self._insert(model, rows[middle:], former)
            return
        for (key, _), version in zip(rows, versions, strict=True):
            self.written[key] = f"{model._meta.model_name}:{version.pk}"

    def _fail(self, key, reason, former):
        self.failures[key] = str(reason).strip()
        if key in former:
            # What was recorded stays true until something can replace it.
            replaced = type(former[key]).objects.get(pk=former[key].pk)
            restored = replaced._derive(replaced.valid, {})
            restored.save()
            self.written[key] = f"{restored._meta.model_name}:{restored.pk}"
