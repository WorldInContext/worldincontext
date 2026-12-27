import uuid

from django.contrib.gis.db import models
from django.contrib.gis.db.models.functions import IsEmpty, IsValid
from django.contrib.gis.geos import Polygon
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.db.models import F, Q
from django_temporal_core.models import VersionedRecord


class Territory(models.Model):
    """Any place worth identifying: a country, a delivery zone, a river basin.

    It only carries an identity. Everything that can change or be disputed (names, codes,
    types, geometries, relations) is a versioned fact about it.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.CharField(
        max_length=200,
        db_comment="Working label for editors. Never display it: use the versioned names.",
    )

    class Meta:
        verbose_name_plural = "territories"

    def __str__(self):
        return self.label


class Reference(models.Model):
    """A vocabulary entry chosen by the project using this library, which provides none."""

    key = models.SlugField(
        max_length=100, unique=True, db_comment="Stable key used by queries and other languages."
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Perspective(Reference):
    """The declared viewpoint or convention behind a geometry, a type or a relation."""


class CodeScheme(Reference):
    """A system of external codes, such as ISO 3166-1 alpha-3."""


class TerritoryType(Reference):
    """A kind of territory, such as a state, a region or a delivery zone."""


class RelationType(Reference):
    """What a relation means, read from subject to object: "part of", "successor of"."""


def _one_at_a_time(name, *fields):
    """Forbid two versions with the same ``fields`` from being certainly valid together.

    VersionedRecord only guarantees this between versions of one record.
    """
    return ExclusionConstraint(
        name=f"%(app_label)s_%(class)s_{name}",
        expressions=[
            *((field, RangeOperators.EQUAL) for field in fields),
            ("valid_certain", RangeOperators.OVERLAPS),
            ("known_range", RangeOperators.OVERLAPS),
        ],
    )


class SourcedVersion(VersionedRecord):
    """A versioned fact that says where it comes from."""

    source = models.TextField(
        db_comment="Citation or URL of the evidence. Pass a new one when correcting a version."
    )

    class Meta(VersionedRecord.Meta):
        abstract = True
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(condition=~Q(source=""), name="%(app_label)s_%(class)s_sourced"),
        ]


class TerritoryName(SourcedVersion):
    """The usual name of a territory in one language."""

    territory = models.ForeignKey(Territory, on_delete=models.PROTECT, related_name="names")
    language = models.CharField(max_length=35, db_comment="BCP 47 tag, such as fr or pt-BR.")
    name = models.CharField(max_length=200)

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            models.CheckConstraint(
                condition=Q(language__regex=r"^[a-z]{2,3}(-[A-Za-z0-9]{1,8})*$"),
                name="%(app_label)s_%(class)s_language",
            ),
            _one_at_a_time("one_per_language", "territory", "language"),
        ]

    def __str__(self):
        return f"{self.name} ({self.language})"


class TerritoryCode(SourcedVersion):
    """An external code. Schemes may reuse a code for another territory at another time."""

    territory = models.ForeignKey(Territory, on_delete=models.PROTECT, related_name="codes")
    scheme = models.ForeignKey(CodeScheme, on_delete=models.PROTECT, related_name="codes")
    code = models.CharField(max_length=100)

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            _one_at_a_time("one_territory", "scheme", "code"),
        ]

    def __str__(self):
        return self.code


class TypeAssignment(SourcedVersion):
    """The type of a territory from one perspective. Several types can apply together."""

    territory = models.ForeignKey(Territory, on_delete=models.PROTECT, related_name="types")
    type = models.ForeignKey(TerritoryType, on_delete=models.PROTECT, related_name="assignments")
    perspective = models.ForeignKey(Perspective, on_delete=models.PROTECT, related_name="+")

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            _one_at_a_time("no_duplicate", "territory", "type", "perspective"),
        ]

    def __str__(self):
        return f"{self.territory}: {self.type}"


class GeometryVersion(SourcedVersion):
    """The shape of a territory from one perspective, in WGS 84 longitude and latitude."""

    territory = models.ForeignKey(Territory, on_delete=models.PROTECT, related_name="geometries")
    perspective = models.ForeignKey(Perspective, on_delete=models.PROTECT, related_name="+")
    geometry = models.GeometryField(srid=4326)

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            models.CheckConstraint(
                condition=Q(IsValid("geometry")) & ~Q(IsEmpty("geometry")),
                name="%(app_label)s_%(class)s_valid_shape",
            ),
            models.CheckConstraint(
                # Catches projected coordinates labelled as WGS 84.
                condition=Q(geometry__contained=Polygon.from_bbox((-180, -90, 180, 90))),
                name="%(app_label)s_%(class)s_in_wgs84",
            ),
            _one_at_a_time("one_per_view", "territory", "perspective"),
        ]

    def __str__(self):
        return f"{self.territory} ({self.perspective})"


class TerritoryRelation(SourcedVersion):
    """A directed relation between territories, from one perspective.

    Each relation type forms its own graph, so a territory can belong to several hierarchies.
    A merger, a split or a succession is one relation per pair, valid from the event onwards.
    """

    subject = models.ForeignKey(Territory, on_delete=models.PROTECT, related_name="relations")
    type = models.ForeignKey(RelationType, on_delete=models.PROTECT, related_name="relations")
    object = models.ForeignKey(
        Territory, on_delete=models.PROTECT, related_name="inverse_relations"
    )
    perspective = models.ForeignKey(Perspective, on_delete=models.PROTECT, related_name="+")

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            models.CheckConstraint(
                condition=~Q(subject=F("object")), name="%(app_label)s_%(class)s_not_itself"
            ),
            _one_at_a_time("no_duplicate", "subject", "type", "object", "perspective"),
        ]

    def __str__(self):
        return f"{self.subject} {self.type} {self.object}"
