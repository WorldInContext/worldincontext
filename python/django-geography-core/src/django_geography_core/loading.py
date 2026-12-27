"""Record facts from an external source, and revise them when the source changes.

``TerritoryLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

import uuid
from dataclasses import dataclass, field

from django.contrib.gis.geos import GEOSGeometry
from django.db import DatabaseError, transaction
from django.db.models import Q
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


_MODELS = {
    NameFact: models.TerritoryName,
    CodeFact: models.TerritoryCode,
    TypeFact: models.TypeAssignment,
    ShapeFact: models.GeometryVersion,
    RelationFact: models.TerritoryRelation,
}
_VERSIONED = {model._meta.model_name: model for model in _MODELS.values()}
_TERRITORY = models.Territory._meta.model_name
#: Fields given by the key of a vocabulary entry, except the type, which depends on the fact.
_VOCABULARY = {"scheme": models.CodeScheme, "perspective": models.Perspective}
_TYPES = {TypeFact: models.TerritoryType, RelationFact: models.RelationType}
_REVISED = "Revised by hand since the last import: left as it is."


class _Unknown(Exception):
    """The fact refers to something that does not exist."""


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
        self._add_territories(changes)
        former = self._close(changes, targets)
        self._add_versions(changes, former)
        return self.written, self.failures

    def _add_territories(self, changes):
        mine = set(self.territories.values())
        for key, fact in changes.created.items():
            if not isinstance(fact, TerritoryFact):
                continue
            territory_id = uuid.uuid5(self.namespace, key)
            if not models.Territory.objects.filter(pk=territory_id).exists():
                twin = self._twin(fact, mine)
                if twin:
                    territory_id = twin
                else:
                    models.Territory.objects.create(pk=territory_id, label=fact.label[:200])
            mine.add(territory_id)
            self.territories[key] = territory_id
            self.written[key] = f"{_TERRITORY}:{territory_id}"

    def _twin(self, fact, mine):
        """The only territory of other sources that shares a code, or None."""
        found = set()
        for scheme, code, valid in fact.codes:
            rivals = models.TerritoryCode.objects.current().filter(scheme__key=scheme, code=code)
            if valid.end.latest:
                rivals = rivals.filter(
                    Q(valid_from_earliest=None) | Q(valid_from_earliest__lte=valid.end.latest)
                )
            if valid.start.earliest:
                rivals = rivals.filter(
                    Q(valid_to_latest=None) | Q(valid_to_latest__gte=valid.start.earliest)
                )
            found.update(rivals.values_list("territory_id", flat=True))
        found -= mine
        return found.pop() if len(found) == 1 else None

    def _close(self, changes, targets):
        """Close the versions that are replaced or withdrawn, and return the replaced ones."""
        former, by_model = {}, {}
        for key in [*changes.updated, *changes.withdrawn]:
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

    def _add_versions(self, changes, former):
        by_model = {}
        for key, fact in [*changes.created.items(), *changes.updated.items()]:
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
