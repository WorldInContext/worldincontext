from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord


class Source(AuditedModel):
    """A published dataset, precise enough for a reader to find the sites again."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=300)
    publisher = models.CharField(max_length=200)
    url = models.URLField(max_length=500, blank=True)
    license = models.CharField(max_length=200, blank=True)
    note = models.TextField(
        blank=True, db_comment="What a reader must know about this source, such as its scope."
    )
    is_published = models.BooleanField(
        default=True, db_comment="Readers must never see the sites of a source without it."
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class Kind(AuditedModel):
    """A list of sites that is read on its own, such as the world heritage or the monuments.

    The project using this library declares the ones it needs.
    """

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0, db_comment="Order of display.")

    class Meta:
        ordering = ["position", "code"]

    def __str__(self):
        return self.name


class Start(models.TextChoices):
    """What the start of the period of a site is."""

    BUILT = "built"
    #: For a monument whose construction is not dated, it was there before.
    LISTED = "listed"


class Site(VersionedRecord):
    """One version of what a source says about a site.

    ``valid`` goes from its construction, or from its protection, as ``starts_when`` says, to its
    destruction or to the end of its protection. Use ``correct()`` when the source revises it.
    """

    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="sites")
    kind = models.ForeignKey(Kind, on_delete=models.PROTECT, related_name="sites")
    code = models.CharField(
        max_length=100, blank=True, db_index=True, db_comment="In the source, if it has one."
    )
    name = models.CharField(max_length=300)
    nature = models.CharField(
        max_length=200, blank=True, db_comment="What it is, such as a castle or a natural site."
    )
    location = models.CharField(
        max_length=300, blank=True, db_comment="The town, the region or the country of today."
    )
    latitude = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        db_comment="WGS 84. For a wide or scattered site, somewhere in it: only draw a mark.",
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    starts_when = models.CharField(
        max_length=10,
        choices=Start,
        db_comment="What the start of the period is: built, or listed, when it was protected.",
    )
    built = models.CharField(
        max_length=200,
        blank=True,
        db_comment="When it was built, in words, even before the year 1. Empty if not known.",
    )
    protections = models.JSONField(
        default=list,
        blank=True,
        db_comment="List of {name, since} of its protections. since is in words, or empty.",
    )
    renown = models.PositiveIntegerField(
        default=0, db_comment="Only to show the best known first. Its scale is that of the source."
    )
    url = models.URLField(max_length=500, blank=True, db_comment="Its page in the source.")

    class Meta(VersionedRecord.Meta):
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(condition=~Q(name=""), name="%(app_label)s_%(class)s_named"),
            models.CheckConstraint(
                condition=Q(starts_when__in=Start.values), name="%(app_label)s_%(class)s_start"
            ),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True, longitude__isnull=True)
                | Q(
                    latitude__isnull=False,
                    longitude__isnull=False,
                    latitude__range=(-90, 90),
                    longitude__range=(-180, 180),
                ),
                name="%(app_label)s_%(class)s_point",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if not isinstance(self.protections, list) or any(
            not isinstance(one, dict)
            or set(one) != {"name", "since"}
            or not all(isinstance(value, str) for value in one.values())
            or not one["name"]
            for one in self.protections
        ):
            raise ValidationError(
                {"protections": "Each protection must have a name and a since, in words."}
            )
