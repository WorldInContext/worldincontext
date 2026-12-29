"""Record facts from an external source, and revise them when the source changes.

``TerritoryLoader`` and ``EmblemImageLoader`` are sinks for django-data-bridge, but they only rely
on the shape of what they receive, so this package does not depend on it.
"""

import uuid
from dataclasses import dataclass, field

from django.contrib.gis.geos import GEOSGeometry
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from . import models

_BATCH = 500


def _source():
    # A new edition of a source that says the same thing is not a change.
    return field(metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class TerritoryFact:
    """A territory that the source identifies. Other facts refer to it by its key.

    ``codes`` are external codes with their validity. A territory of another source that has
    one of them at the same time, or just before or after, is the same territory.
    """

    label: str
    codes: tuple[tuple[str, str, TemporalRange], ...] = ()


@dataclass(frozen=True, kw_only=True)
class NameFact:
    """``territory`` is a key, or the UUID of a territory already recorded."""

    territory: str | uuid.UUID
    language: str
    name: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class CodeFact:
    territory: str
    scheme: str
    code: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class TypeFact:
    territory: str
    type: str
    perspective: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class ShapeFact:
    """``territory`` is a key, or the UUID of a territory already recorded."""

    territory: str | uuid.UUID
    perspective: str
    #: Well-known binary, in WGS 84 longitude and latitude.
    geometry: bytes
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class RelationFact:
    """``subject`` and ``object`` are keys, or the UUID of territories already recorded."""

    subject: str | uuid.UUID
    type: str
    object: str | uuid.UUID
    perspective: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class EmblemFact:
    """``territory`` is a key, or the UUID of a territory already recorded."""

    territory: str | uuid.UUID
    kind: str
    #: Key of an ``EmblemImage``, which can be recorded later.
    image: str
    is_unofficial: bool = False
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class EmblemImageFact:
    key: str
    content: bytes
    media_type: str
    license: str
    page_url: str
    checksum: str = ""
    author: str = ""
    license_url: str = ""
    restrictions: str = ""


_MODELS = {
    NameFact: models.TerritoryName,
    CodeFact: models.TerritoryCode,
    TypeFact: models.TypeAssignment,
    ShapeFact: models.GeometryVersion,
    RelationFact: models.TerritoryRelation,
    EmblemFact: models.TerritoryEmblem,
}
_VERSIONED = {model._meta.model_name: model for model in _MODELS.values()}
_TERRITORY = models.Territory._meta.model_name
#: Fields given by the key of a vocabulary entry, except the type, which depends on the fact.
_VOCABULARY = {"scheme": models.CodeScheme, "perspective": models.Perspective}
_TYPES = {TypeFact: models.TerritoryType, RelationFact: models.RelationType}
_REVISED = "Revised by hand since the last import: left as it is."


class _Unknown(Exception):
    """The fact refers to something that does not exist."""


def _refers_to(fact, keys):
    return any(getattr(fact, name, None) in keys for name in ("territory", "subject", "object"))


class TerritoryLoader:
    """Writes the facts of one source. ``namespace`` identifies the source for good."""

    def __init__(self, namespace: str):
        self.namespace = uuid.uuid5(uuid.NAMESPACE_URL, f"django-geography-core:{namespace}")

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        self.written, self.failures = {}, {}
        self.vocabulary = {}
        self.territories = {
            key: uuid.UUID(target.partition(":")[2])
            for key, target in targets.items()
            if target.startswith(f"{_TERRITORY}:")
        }
        self.rivals = self._codes_of_others(changes, targets)
        moved = self._reunite(changes)
        self._add_territories(changes)
        updated = changes.updated | {
            key: fact for key, fact in changes.kept.items() if _refers_to(fact, moved)
        }
        former = self._close([*updated, *changes.withdrawn], targets)
        self._add_versions(changes.created | updated, former)
        return self.written, self.failures

    def _codes_of_others(self, changes, targets):
        """The current codes that other sources give, with their territory and validity."""
        facts = (*changes.created.values(), *changes.updated.values(), *changes.kept.values())
        if not any(isinstance(fact, TerritoryFact) and fact.codes for fact in facts):
            return {}
        prefix = f"{models.TerritoryCode._meta.model_name}:"
        mine = {
            int(target.removeprefix(prefix))
            for target in targets.values()
            if target.startswith(prefix)
        }
        rivals = {}
        codes = models.TerritoryCode.objects.current().values_list(
            "pk", "scheme__key", "code", "territory_id", "valid_from_earliest", "valid_to_latest"
        )
        for pk, scheme, code, territory_id, start, end in codes:
            if pk not in mine:
                rivals.setdefault((scheme, code), []).append((territory_id, start, end))
        return rivals

    def _reunite(self, changes):
        """Move to the territory of another source those that turn out to be the same.

        Two sources were loaded apart if they shared no code at that time. Return the keys of
        the territories that moved.
        """
        mine = set(self.territories.values())
        candidates = {}
        for key, fact in [*changes.updated.items(), *changes.kept.items()]:
            if not isinstance(fact, TerritoryFact):
                continue
            sharing = self._sharing(fact)
            if len(sharing - mine) == 1 and self.territories[key] not in sharing:
                candidates.setdefault((sharing - mine).pop(), []).append(key)
        moved = set()
        for territory_id, keys in candidates.items():
            if len(keys) == 1:  # Otherwise nothing says which one it is.
                self.territories[keys[0]] = territory_id
                self.written[keys[0]] = f"{_TERRITORY}:{territory_id}"
                moved.add(keys[0])
        return moved

    def _add_territories(self, changes):
        mine = set(self.territories.values())
        for key, fact in changes.created.items():
            if not isinstance(fact, TerritoryFact):
                continue
            territory_id = uuid.uuid5(self.namespace, key)
            if not models.Territory.objects.filter(pk=territory_id).exists():
                twins = self._sharing(fact) - mine
                if len(twins) == 1:
                    territory_id = twins.pop()
                else:
                    models.Territory.objects.create(pk=territory_id, label=fact.label[:200])
            mine.add(territory_id)
            self.territories[key] = territory_id
            self.written[key] = f"{_TERRITORY}:{territory_id}"

    def _sharing(self, fact):
        """The territories to which other sources give one of the codes of ``fact``."""
        return {
            territory_id
            for scheme, code, valid in fact.codes
            for territory_id, start, end in self.rivals.get((scheme, code), ())
            if (start is None or valid.end.latest is None or start <= valid.end.latest)
            and (end is None or valid.start.earliest is None or end >= valid.start.earliest)
        }

    def _close(self, keys, targets):
        """Close the versions that are replaced or withdrawn, and return them."""
        former, by_model = {}, {}
        for key in keys:
            name, _, pk = targets[key].partition(":")
            if name != _TERRITORY:  # The identity of a territory outlives its facts.
                by_model.setdefault(name, {})[int(pk)] = key
        for name, keys in by_model.items():
            versions = _VERSIONED[name].objects.filter(pk__in=keys)
            if name == models.GeometryVersion._meta.model_name:
                versions = versions.defer("geometry")
            found = {version.pk: version for version in versions}
            for pk, key in keys.items():
                version = found.get(pk)
                if version is None or version.known_to is not None:
                    self.failures[key] = _REVISED
                    continue
                version.retract()
                former[key] = version
        return former

    def _add_versions(self, facts, former):
        by_model = {}
        for key, fact in facts.items():
            if key in self.failures or isinstance(fact, TerritoryFact):
                continue
            try:
                values = self._values(fact)
            except _Unknown as error:
                self._fail(key, error, former)
                continue
            if key in former:
                values["record_id"] = former[key].record_id
            by_model.setdefault(_MODELS[type(fact)], []).append((key, values))
        for model, rows in by_model.items():
            for start in range(0, len(rows), _BATCH):
                self._insert(model, rows[start : start + _BATCH], former)

    def _values(self, fact):
        values = {}
        for name, value in vars(fact).items():
            if name in ("territory", "subject", "object"):
                values[f"{name}_id"] = self._territory(value)
            elif name in _VOCABULARY or name == "type":
                values[f"{name}_id"] = self._entry(
                    _VOCABULARY.get(name) or _TYPES[type(fact)], value
                )
            elif name == "geometry":
                values[name] = GEOSGeometry(memoryview(value), srid=4326)
            else:
                values[name] = value
        return values

    def _territory(self, reference):
        if isinstance(reference, uuid.UUID):
            return reference
        if reference not in self.territories:
            raise _Unknown(f"Unknown territory: {reference}")
        return self.territories[reference]

    def _entry(self, model, key):
        if model not in self.vocabulary:
            self.vocabulary[model] = dict(model.objects.values_list("key", "pk"))
        if key not in self.vocabulary[model]:
            raise _Unknown(f"Unknown {model._meta.verbose_name}: {key}")
        return self.vocabulary[model][key]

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


class EmblemImageLoader:
    """Writes images. One that the library withdraws is deleted: it may not be shown any more."""

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        written, failures = {}, {}
        for key, fact in {**changes.created, **changes.updated}.items():
            values = dict(vars(fact))
            try:
                with transaction.atomic():
                    models.EmblemImage.objects.update_or_create(
                        key=values.pop("key"), defaults=values
                    )
            except (DatabaseError, ValueError) as error:
                failures[key] = str(error).strip()
            else:
                written[key] = fact.key
        withdrawn = [targets[key] for key in changes.withdrawn]
        models.EmblemImage.objects.filter(key__in=withdrawn).delete()
        return written, failures
