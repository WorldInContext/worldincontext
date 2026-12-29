from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord


class Source(AuditedModel):
    """A published dataset, precise enough for a reader to find the events again."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=300)
    publisher = models.CharField(max_length=200)
    url = models.URLField(max_length=500, blank=True)
    license = models.CharField(max_length=200, blank=True)
    note = models.TextField(
        blank=True, db_comment="What a reader must know about this source, such as its scope."
    )
    is_published = models.BooleanField(
        default=True, db_comment="Readers must never see the events of a source without it."
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class Category(AuditedModel):
    """A kind of event: an epidemic, a war, a treaty, an earthquake.

    The project using this library declares the ones it needs.
    """

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0, db_comment="Order of display.")

    class Meta:
        ordering = ["position", "code"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Place(AuditedModel):
    """A town, a region or a country where events happened, known by a code of a register."""

    scheme = models.CharField(max_length=100, db_comment="Register of the code.")
    code = models.CharField(max_length=100)
    name = models.CharField(max_length=300, blank=True, db_comment="Empty if not known yet.")
    latitude = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        db_comment="WGS 84. For a region or a country, somewhere in the middle: only draw a mark.",
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    area_km2 = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        db_comment="Tells a town from a country; NULL if it is not known.",
    )
    citation = models.TextField(blank=True, db_comment="Source of the name and of the point.")

    class Meta:
        ordering = ["scheme", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["scheme", "code"], name="%(app_label)s_%(class)s_unique"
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
            models.CheckConstraint(
                condition=Q(area_km2__isnull=True) | Q(area_km2__gt=0),
                name="%(app_label)s_%(class)s_area",
            ),
        ]

    def __str__(self):
        return f"{self.name or '?'} ({self.code})"


class Event(VersionedRecord):
    """One version of what a source says about an event.

    ``valid`` goes from its first day to the day after its last one, as precisely as the source
    says. Use ``correct()`` when the source revises it.
    """

    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="events")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="events")
    code = models.CharField(
        max_length=100, blank=True, db_index=True, db_comment="In the source, if it has one."
    )
    part_of = models.JSONField(
        default=list,
        blank=True,
        db_comment="Codes, in the same source, of the wider events that it belongs to, such as "
        "the war of a battle. The most telling first. They can be missing from the events.",
    )
    title = models.CharField(max_length=300)
    location = models.TextField(
        blank=True, db_comment="Where it happened, in the words of the source."
    )
    places = models.JSONField(
        default=list,
        blank=True,
        db_comment="List of {scheme, code} of the places recognized in the location. It can be "
        "incomplete or empty.",
    )
    deaths = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        db_comment="Of the whole event, never of each place; NULL if not known: never show 0.",
    )
    deaths_below = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        db_comment="When the source only says that there were fewer deaths than this.",
    )
    citation = models.TextField(blank=True, db_comment="The works that the source relies on.")
    note = models.TextField(blank=True, db_comment="A remark of the source, in its language.")

    class Meta(VersionedRecord.Meta):
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(condition=~Q(title=""), name="%(app_label)s_%(class)s_titled"),
            models.CheckConstraint(
                condition=Q(deaths__isnull=True) | Q(deaths_below__isnull=True),
                name="%(app_label)s_%(class)s_deaths",
            ),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if reason := places_problem(self.places):
            raise ValidationError({"places": reason})
        if not isinstance(self.part_of, list) or not all(
            isinstance(code, str) and code for code in self.part_of
        ):
            raise ValidationError({"part_of": "This must be a list of codes."})


def places_problem(places):
    """Why these places cannot be recorded, or an empty string."""
    if not isinstance(places, list) or any(
        not isinstance(place, dict)
        or set(place) != {"scheme", "code"}
        or not all(isinstance(value, str) and value for value in place.values())
        for place in places
    ):
        return "Each place must have a scheme and a code, and nothing else."
    known = {(place["scheme"], place["code"]) for place in places}
    if len(known) < len(places):
        return "A place is given twice."
    if missing := known - set(Place.objects.values_list("scheme", "code")):
        return f"Unknown places: {', '.join(sorted(map('/'.join, missing)))}."
    return ""
