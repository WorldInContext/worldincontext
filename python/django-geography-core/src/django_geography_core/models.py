import uuid

from django.contrib.gis.db import models
from django.contrib.gis.db.models.functions import IsEmpty, IsValid
from django.contrib.gis.geos import Polygon
from django.db.models import F, Q
from django_temporal_core import NoCertainOverlap
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord


class Territory(AuditedModel):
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


class Reference(AuditedModel):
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

    by_parent = models.BooleanField(
        default=False,
        db_default=False,
        db_comment="Too many shapes for one map: ask for those that are part of one territory.",
    )


class CodeScheme(Reference):
    """A system of external codes, such as ISO 3166-1 alpha-3."""


class TerritoryType(Reference):
    """A kind of territory, such as a state, a region or a delivery zone."""


class RelationType(Reference):
    """What a relation means, read from subject to object: "part of", "successor of"."""


def _one_at_a_time(name, *fields):
    """Forbid two versions with the same ``fields`` from being certainly valid together.

    VersionedRecord only forbids it between versions of one record.
    """
    return NoCertainOverlap(fields=list(fields), name=f"%(app_label)s_%(class)s_{name}")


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


class EmblemKind(models.TextChoices):
    FLAG = "flag"
    COAT_OF_ARMS = "coat-of-arms"


class EmblemImage(AuditedModel):
    """The drawing of one or several emblems, with the credit that its licence asks for."""

    key = models.CharField(
        max_length=300, unique=True, db_comment="Name of the file in the library it comes from."
    )
    content = models.BinaryField(db_comment="A small image, ready to show.")
    media_type = models.CharField(max_length=100, db_comment="Of the content, such as image/png.")
    checksum = models.CharField(
        max_length=100, blank=True, db_comment="Of the original file, to know when it changes."
    )
    author = models.CharField(max_length=500, blank=True, db_comment="Empty if not given.")
    license = models.CharField(max_length=200)
    license_url = models.URLField(max_length=500, blank=True)
    page_url = models.URLField(max_length=1000, db_comment="Where a reader finds the original.")
    restrictions = models.CharField(
        max_length=200,
        blank=True,
        db_comment="Limits other than copyright, in the words of the library, separated by |.",
    )

    class Meta:
        ordering = ["key"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(license=""), name="%(app_label)s_%(class)s_licensed"
            ),
        ]

    def __str__(self):
        return self.key


class TerritoryEmblem(SourcedVersion):
    """A flag or a coat of arms of a territory. Several of a kind can be in use together."""

    territory = models.ForeignKey(Territory, on_delete=models.PROTECT, related_name="emblems")
    kind = models.CharField(max_length=20, choices=EmblemKind)
    image = models.CharField(
        max_length=300,
        db_index=True,
        db_comment="Key of the image. Without this image, the emblem is not shown.",
    )
    is_unofficial = models.BooleanField(
        default=False,
        db_comment="Known to be a proposal or a custom. False does not mean that it is official.",
    )

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            models.CheckConstraint(
                condition=Q(kind__in=EmblemKind.values), name="%(app_label)s_%(class)s_kind"
            ),
            _one_at_a_time("no_duplicate", "territory", "kind", "image"),
        ]

    def __str__(self):
        return f"{self.territory}: {self.image}"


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
