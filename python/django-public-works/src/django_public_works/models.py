from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord

from . import contractors
from .amounts import problem
from .text import SearchableField


class Nature(models.TextChoices):
    """What the lines of a source are."""

    WORKS = "works", "public works"
    #: What public bodies buy, apart from works: supplies and services.
    PURCHASES = "purchases", "purchases"
    #: Money given without anything in return, such as to an association.
    GRANTS = "grants", "grants"


class Source(AuditedModel):
    """A published dataset, precise enough for a reader to find the works again."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=300)
    publisher = models.CharField(max_length=200)
    url = models.URLField(max_length=500, blank=True)
    license = models.CharField(max_length=200, blank=True)
    nature = models.CharField(
        max_length=20,
        choices=Nature,
        default=Nature.WORKS,
        db_default=Nature.WORKS,
        db_comment="What its lines are: works, purchases or grants.",
    )
    note = models.TextField(
        blank=True, db_comment="What a reader must know about this source, such as its scope."
    )
    is_published = models.BooleanField(
        default=True, db_comment="Readers must never see the works of a source without it."
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class AmountKind(AuditedModel):
    """What an amount is: a planned cost, a contract, a final cost, a grant.

    The project using this library declares the kinds that its sources give.
    """

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    is_cost = models.BooleanField(
        db_comment="Whether it is a cost of the works, rather than a part of their funding."
    )
    position = models.PositiveSmallIntegerField(default=0, db_comment="Order of display.")

    class Meta:
        ordering = ["position", "code"]

    def __str__(self):
        return self.name


class Place(AuditedModel):
    """Where works are, as precisely as a source says: an address, a city, a county.

    It is known by a code of an official register, so that it can be matched with the
    territories of another application. The point only serves to draw a mark.
    """

    scheme = models.CharField(max_length=100, db_comment="Register of the code.")
    code = models.CharField(max_length=100)
    name = models.CharField(max_length=300, blank=True, db_comment="Empty if not known yet.")
    level = models.CharField(
        max_length=50, db_comment="How precise it is, such as address, municipality or county."
    )
    latitude = models.DecimalField(
        max_digits=8, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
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
        ]

    def __str__(self):
        return f"{self.name or '?'} ({self.code})"


class Work(VersionedRecord):
    """One version of what a source says about public works.

    ``valid`` is the period that the source attaches to them: a budget year, or the days from
    the start to the end of the works. Use ``correct()`` when the source revises them.
    """

    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="works")
    reference = models.CharField(
        max_length=200, blank=True, db_comment="Identifier given by the source; empty if none."
    )
    title = models.TextField(db_comment="In the words of the source.")
    title_search = SearchableField(
        of="title", db_comment="The title in lower case, without accents nor punctuation."
    )
    place = models.ForeignKey(
        Place,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="works",
        db_comment="The most precise place that the source gives; NULL if it gives none.",
    )
    owner_name = models.CharField(
        max_length=300, blank=True, db_comment="The public body in charge, as the source writes it."
    )
    owner_scheme = models.CharField(
        max_length=50, blank=True, db_comment="Register of the code of the owner, such as siren."
    )
    owner_code = models.CharField(max_length=100, blank=True)
    program = models.CharField(
        max_length=200, blank=True, db_comment="Funding programme, in the words of the source."
    )
    category_scheme = models.CharField(
        max_length=50, blank=True, db_comment="Classification of the category, such as cpv."
    )
    category_code = models.CharField(
        max_length=100, blank=True, db_comment="Type of works, only if the source states it."
    )
    amounts = models.JSONField(
        default=list,
        blank=True,
        db_comment="List of {kind, value, currency, with_tax}. A missing kind was not given: "
        "never show 0 for it.",
    )
    contractors = models.JSONField(
        default=list,
        blank=True,
        db_comment="List of {name, scheme, code} of the companies chosen for the works. Empty if "
        "the source gives none.",
    )

    class Meta(VersionedRecord.Meta):
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(condition=~Q(title=""), name="%(app_label)s_%(class)s_titled"),
            models.CheckConstraint(
                condition=Q(owner_scheme="", owner_code="")
                | (~Q(owner_scheme="") & ~Q(owner_code="")),
                name="%(app_label)s_%(class)s_owner_code",
            ),
            models.CheckConstraint(
                condition=Q(category_scheme="", category_code="")
                | (~Q(category_scheme="") & ~Q(category_code="")),
                name="%(app_label)s_%(class)s_category",
            ),
        ]

    def __str__(self):
        return self.title[:100]

    def clean(self):
        super().clean()
        kinds = set(AmountKind.objects.values_list("code", flat=True))
        if reason := problem(self.amounts, kinds):
            raise ValidationError({"amounts": reason})
        if reason := contractors.problem(self.contractors):
            raise ValidationError({"contractors": reason})
