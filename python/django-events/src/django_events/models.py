from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Place, Source, VersionedRecord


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
    # The other registers can have many places, for other facts.
    registers = Place.objects.filter(scheme__in={scheme for scheme, _ in known})
    if missing := known - set(registers.values_list("scheme", "code")):
        return f"Unknown places: {', '.join(sorted(map('/'.join, missing)))}."
    return ""
