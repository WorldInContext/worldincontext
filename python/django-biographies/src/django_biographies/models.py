from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord


class Domain(AuditedModel):
    """What people are known for, such as the sciences or the music: a list read on its own.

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


class Person(VersionedRecord):
    """One version of what a source says about someone who is widely known.

    ``valid`` goes from the birth to the death. Where the person was is in the steps.

    Only what made this person known belongs here. There is deliberately no field for an address,
    a religion, the health or the family: do not add them.
    """

    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="people")
    code = models.CharField(
        max_length=100,
        db_index=True,
        db_comment="Shared by all the sources that speak of this person: the steps refer to it.",
    )
    name = models.CharField(max_length=300)
    description = models.CharField(
        max_length=300, blank=True, db_comment="In a few words, such as a Polish chemist."
    )
    domains = models.JSONField(default=list, db_comment="List of the codes of its domains.")
    born = models.CharField(
        max_length=200, blank=True, db_comment="In words. Empty if it is not known."
    )
    died = models.CharField(
        max_length=200, blank=True, db_comment="In words. Empty if alive, or if it is not known."
    )
    renown = models.PositiveIntegerField(
        default=0, db_comment="Only to show the best known first. Its scale is that of the source."
    )
    url = models.URLField(max_length=500, blank=True, db_comment="Its page in the source.")

    class Meta(VersionedRecord.Meta):
        verbose_name_plural = "people"
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=~Q(name="") & ~Q(code=""), name="%(app_label)s_%(class)s_named"
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        known = set(Domain.objects.values_list("code", flat=True))
        if not isinstance(self.domains, list) or not self.domains or set(self.domains) - known:
            raise ValidationError({"domains": "Give a list of codes of domains, at least one."})


class StepKind(models.TextChoices):
    BIRTH = "birth"
    STUDY = "study"
    WORK = "work"
    RESIDENCE = "residence"
    AWARD = "award"
    DEATH = "death"


class Step(VersionedRecord):
    """One version of what a source says about a step of a life.

    The bounds of ``valid`` are often unknown: the step happened, and nobody says when.
    """

    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="life_steps")
    person = models.CharField(
        max_length=100,
        db_index=True,
        db_comment="Code of the person. Another source can be the one that describes them.",
    )
    kind = models.CharField(max_length=20, choices=StepKind)
    title = models.CharField(
        max_length=300,
        blank=True,
        db_comment="The school, the employer or the award. Empty if only the place is known.",
    )
    detail = models.TextField(
        blank=True, db_comment="Such as a diploma, or why an award was given."
    )
    location = models.CharField(
        max_length=300, blank=True, db_comment="The town or the country, by its name of today."
    )
    latitude = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        db_comment="WGS 84. For a town or a country, somewhere in it: only draw a mark.",
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    url = models.URLField(max_length=500, blank=True, db_comment="Its page in the source.")

    class Meta(VersionedRecord.Meta):
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=Q(kind__in=StepKind.values), name="%(app_label)s_%(class)s_kind"
            ),
            models.CheckConstraint(
                condition=~Q(person="")
                & (~Q(title="") | ~Q(location="") | Q(kind="birth") | Q(kind="death")),
                name="%(app_label)s_%(class)s_told",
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
        return f"{self.get_kind_display()}: {self.title or self.location or self.person}"
