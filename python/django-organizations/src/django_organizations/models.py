import uuid

from django.db import models
from django.db.models import Q
from django_temporal_core import NoCertainOverlap
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord


class Organization(AuditedModel):
    """Any body worth identifying: a company, an association, a public body.

    It only carries an identity. Everything that can change or be disputed is a versioned fact.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.CharField(
        max_length=300,
        db_comment="Working label for editors. Never display it: use the versioned facts.",
    )
    same_as = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="aliases",
        db_comment="The same organization, recorded before anybody knew it: read the facts of both "
        "together. It never points to one that has a same_as itself.",
    )

    def __str__(self):
        return self.label


class Reference(AuditedModel):
    """A vocabulary entry chosen by the project using this library, which provides none."""

    key = models.SlugField(
        max_length=100, unique=True, db_comment="Stable key used by queries and other languages."
    )
    name = models.CharField(max_length=200)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class CodeScheme(Reference):
    """A register or a system of identifiers, national or not, such as SIREN or LEI."""


class Property(Reference):
    """Something to say about an organization, such as its name, its activity or its size."""


class SiteKind(Reference):
    """What an organization does at a place, such as its headquarters or a plant."""


class SourcedVersion(VersionedRecord):
    """What one source says of an organization, over a period.

    Sources never overwrite each other: whoever reads the facts chooses which one to believe.
    """

    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="%(class)ss"
    )
    origin = models.SlugField(
        max_length=100, db_comment="Stable key of the source, the same for all its facts."
    )
    source = models.TextField(
        db_comment="Citation or URL of the evidence. Pass a new one when correcting a version."
    )

    class Meta(VersionedRecord.Meta):
        abstract = True
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=~Q(source="") & ~Q(origin=""), name="%(app_label)s_%(class)s_sourced"
            ),
        ]


def _one_at_a_time(name, *fields):
    """Forbid one source from saying two things with the same ``fields`` for the same day."""
    return NoCertainOverlap(fields=["origin", *fields], name=f"%(app_label)s_%(class)s_{name}")


class Code(SourcedVersion):
    """An identifier in a register. It is what several sources have in common."""

    scheme = models.ForeignKey(CodeScheme, on_delete=models.PROTECT, related_name="codes")
    code = models.CharField(
        max_length=100, db_comment="As the register writes it, without spaces nor punctuation."
    )

    class Meta(SourcedVersion.Meta):
        indexes = [
            *SourcedVersion.Meta.indexes,
            models.Index(fields=["scheme", "code"], name="organizations_code_lookup"),
        ]
        constraints = [
            *SourcedVersion.Meta.constraints,
            _one_at_a_time("one_organization", "scheme", "code"),
        ]

    def __str__(self):
        return self.code


class Lifespan(SourcedVersion):
    """When the organization existed: the validity goes from its creation to its closure."""

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            _one_at_a_time("one_per_source", "organization"),
        ]

    def __str__(self):
        return f"{self.organization} {self.valid}"


class Statement(SourcedVersion):
    """The value of a property over a period."""

    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="statements")
    value = models.CharField(
        max_length=500, db_comment="As the source gives it: a text, or a code of its own."
    )
    label = models.CharField(
        max_length=500, blank=True, db_comment="What a code means; empty if value says it all."
    )
    number = models.DecimalField(
        max_digits=24,
        decimal_places=4,
        null=True,
        blank=True,
        db_comment="To sort and compare: the quantity, or the lower bound of a bracket.",
    )

    class Meta(SourcedVersion.Meta):
        indexes = [
            *SourcedVersion.Meta.indexes,
            models.Index(fields=["organization", "property"], name="organizations_statement_of"),
        ]
        constraints = [
            *SourcedVersion.Meta.constraints,
            _one_at_a_time("one_value", "organization", "property"),
        ]

    def __str__(self):
        return self.label or self.value


class Site(SourcedVersion):
    """Where an organization is. Coordinates are WGS 84 degrees, on every database."""

    kind = models.ForeignKey(SiteKind, on_delete=models.PROTECT, related_name="sites")
    country = models.CharField(
        max_length=2, blank=True, db_comment="ISO 3166-1 alpha-2, in capitals; empty if unknown."
    )
    place = models.CharField(
        max_length=300, blank=True, db_comment="Name of the town, as the source gives it."
    )
    place_code = models.CharField(
        max_length=100, blank=True, db_comment="Official code of the town in its country."
    )
    latitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True)
    longitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True)
    is_approximate = models.BooleanField(
        default=False, db_comment="True if the position is that of the town, not of the site."
    )

    class Meta(SourcedVersion.Meta):
        constraints = [
            *SourcedVersion.Meta.constraints,
            _one_at_a_time("one_per_kind", "organization", "kind"),
            models.CheckConstraint(
                condition=Q(latitude=None, longitude=None)
                | Q(
                    latitude__isnull=False,
                    longitude__isnull=False,
                    latitude__range=(-90, 90),
                    longitude__range=(-180, 180),
                ),
                name="%(app_label)s_%(class)s_in_wgs84",
            ),
        ]

    def __str__(self):
        return f"{self.organization}: {self.place or self.country}"


class WantedOrganization(AuditedModel):
    """An organization to fetch at the next import, since registers are too large to copy.

    ``scheme`` tells which register has it: only the imports that know it look at the request.
    """

    scheme = models.ForeignKey(CodeScheme, on_delete=models.PROTECT, related_name="wanted")
    code = models.CharField(max_length=100)
    reason = models.CharField(
        max_length=300, blank=True, db_comment="Who needs it, for the other administrators."
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scheme", "code"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return f"{self.scheme} {self.code}"
