from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord


class Domain(AuditedModel):
    """What people are known for, such as the sciences or the music: a list read on its own.

    The project using this library declares the ones it needs.
    """

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    position = models.PositiveSmallIntegerField(
        _("position"), default=0, db_comment="Order of display."
    )

    class Meta:
        verbose_name = _("domain")
        verbose_name_plural = _("domains")
        ordering = ["position", "code"]

    def __str__(self):
        return self.name


class Person(VersionedRecord):
    """One version of what a source says about someone who is widely known.

    ``valid`` goes from the birth to the death. Where the person was is in the steps.

    Only what made this person known belongs here. There is deliberately no field for an address,
    a religion, the health or the family: do not add them.
    """

    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="people"
    )
    code = models.CharField(
        _("code"),
        max_length=100,
        db_index=True,
        db_comment="Shared by all the sources that speak of this person: the steps refer to it.",
    )
    name = models.CharField(_("name"), max_length=300)
    description = models.CharField(
        _("description"),
        max_length=300,
        blank=True,
        db_comment="In a few words, such as a Polish chemist.",
    )
    domains = models.JSONField(
        _("domains"), default=list, db_comment="List of the codes of its domains."
    )
    born = models.CharField(
        _("born"), max_length=200, blank=True, db_comment="In words. Empty if it is not known."
    )
    died = models.CharField(
        _("died"),
        max_length=200,
        blank=True,
        db_comment="In words. Empty if alive, or if it is not known.",
    )
    renown = models.PositiveIntegerField(
        _("renown"),
        default=0,
        db_comment="Only to show the best known first. Its scale is that of the source.",
    )
    url = models.URLField(
        _("url"), max_length=500, blank=True, db_comment="Its page in the source."
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("person")
        verbose_name_plural = _("people")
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
            raise ValidationError({"domains": _("Give a list of codes of domains, at least one.")})


class StepKind(models.TextChoices):
    BIRTH = "birth", _("Birth")
    STUDY = "study", _("Study")
    WORK = "work", _("Work")
    RESIDENCE = "residence", _("Residence")
    AWARD = "award", _("Award")
    DEATH = "death", _("Death")


class Step(VersionedRecord):
    """One version of what a source says about a step of a life.

    The bounds of ``valid`` are often unknown: the step happened, and nobody says when.
    """

    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="life_steps"
    )
    person = models.CharField(
        _("person"),
        max_length=100,
        db_index=True,
        db_comment="Code of the person. Another source can be the one that describes them.",
    )
    kind = models.CharField(_("kind"), max_length=20, choices=StepKind)
    title = models.CharField(
        _("title"),
        max_length=300,
        blank=True,
        db_comment="The school, the employer or the award. Empty if only the place is known.",
    )
    detail = models.TextField(
        _("detail"), blank=True, db_comment="Such as a diploma, or why an award was given."
    )
    location = models.CharField(
        _("location"),
        max_length=300,
        blank=True,
        db_comment="The town or the country, by its name of today.",
    )
    latitude = models.DecimalField(
        _("latitude"),
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        db_comment="WGS 84. For a town or a country, somewhere in it: only draw a mark.",
    )
    longitude = models.DecimalField(
        _("longitude"), max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    url = models.URLField(
        _("url"), max_length=500, blank=True, db_comment="Its page in the source."
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("step")
        verbose_name_plural = _("steps")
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


class PlaceKind(models.TextChoices):
    MADE = "made", _("Made there")
    SITE = "site", _("Stands there")
    KEPT = "kept", _("Kept there")
    COUNTRY = "country", _("Only the country")


class Creation(VersionedRecord):
    """One version of what a source says about a discovery or a work, and who made it.

    ``valid`` is the moment when it was made or published. Its start is open when it was before the
    year 1, and both bounds are unknown when nobody says it.
    """

    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="creations"
    )
    code = models.CharField(
        _("code"),
        max_length=100,
        db_index=True,
        db_comment="Shared by all the sources that speak of this creation.",
    )
    name = models.CharField(_("name"), max_length=300)
    description = models.CharField(
        _("description"),
        max_length=300,
        blank=True,
        db_comment="In a few words, such as a painting by someone.",
    )
    domain = models.CharField(
        _("domain"),
        max_length=100,
        db_index=True,
        db_comment="Code of a domain: one of those of the people.",
    )
    authors = models.JSONField(
        _("authors"),
        default=list,
        blank=True,
        db_comment="List of objects with the code and the name of each author, as a person. Some"
        " are not described by any source.",
    )
    movement = models.CharField(
        _("movement"), max_length=300, blank=True, db_comment="In words, such as the impressionism."
    )
    made = models.CharField(
        _("made"),
        max_length=200,
        blank=True,
        db_comment="When, in words. Empty if it is not known.",
    )
    place_kind = models.CharField(
        _("kind of place"),
        max_length=20,
        choices=PlaceKind,
        blank=True,
        db_comment="Where it was made, where it stands, where it is kept, or only the country.",
    )
    location = models.CharField(
        _("location"), max_length=300, blank=True, db_comment="The place, by its name of today."
    )
    latitude = models.DecimalField(
        _("latitude"),
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        db_comment="WGS 84. For a town or a country, somewhere in it: only draw a mark.",
    )
    longitude = models.DecimalField(
        _("longitude"), max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    renown = models.PositiveIntegerField(
        _("renown"),
        default=0,
        db_comment="Only to show the best known first. Its scale is that of the source.",
    )
    url = models.URLField(
        _("url"), max_length=500, blank=True, db_comment="Its page in the source."
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("discovery or work")
        verbose_name_plural = _("discoveries and works")
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=~Q(name="") & ~Q(code="") & ~Q(domain=""),
                name="%(app_label)s_%(class)s_named",
            ),
            models.CheckConstraint(
                condition=Q(place_kind__in=["", *PlaceKind.values]),
                name="%(app_label)s_%(class)s_place",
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
