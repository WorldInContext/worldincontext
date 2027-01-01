from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Place, Source, VersionedRecord

from . import contractors
from .amounts import problem
from .text import SearchableField


class Nature(models.TextChoices):
    """What a line of a source is."""

    WORKS = "works", _("public works")
    #: What public bodies buy, apart from works: supplies and services.
    PURCHASES = "purchases", _("purchases")
    #: Money given without anything in return, such as to an association.
    GRANTS = "grants", _("grants")


class AmountKind(AuditedModel):
    """What an amount is: a planned cost, a contract, a final cost, a grant.

    The project using this library declares the kinds that its sources give.
    """

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    is_cost = models.BooleanField(
        _("is cost"),
        db_comment="Whether it is a cost of the works, rather than a part of their funding.",
    )
    position = models.PositiveSmallIntegerField(
        _("position"), default=0, db_comment="Order of display."
    )

    class Meta:
        verbose_name = _("amount kind")
        verbose_name_plural = _("amount kinds")
        ordering = ["position", "code"]

    def __str__(self):
        return self.name


class Work(VersionedRecord):
    """One version of what a source says about public works.

    ``valid`` is the period that the source attaches to them: a budget year, or the days from
    the start to the end of the works. Use ``correct()`` when the source revises them.
    """

    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="works"
    )
    nature = models.CharField(
        _("nature"),
        max_length=20,
        choices=Nature,
        default=Nature.WORKS,
        db_default=Nature.WORKS,
        db_comment="What it is: works, a purchase or a grant.",
    )
    reference = models.CharField(
        _("reference"),
        max_length=200,
        blank=True,
        db_comment="Identifier given by the source; empty if none.",
    )
    title = models.TextField(_("title"), db_comment="In the words of the source.")
    title_search = SearchableField(
        _("title search"),
        of="title",
        db_comment="The title in lower case, without accents nor punctuation.",
    )
    place = models.ForeignKey(
        Place,
        verbose_name=_("place"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="works",
        db_comment="The most precise place that the source gives; NULL if it gives none.",
    )
    owner_name = models.CharField(
        _("owner name"),
        max_length=300,
        blank=True,
        db_comment="The public body in charge, as the source writes it.",
    )
    owner_scheme = models.CharField(
        _("owner scheme"),
        max_length=50,
        blank=True,
        db_comment="Register of the code of the owner, such as siren.",
    )
    owner_code = models.CharField(_("owner code"), max_length=100, blank=True)
    program = models.CharField(
        _("program"),
        max_length=200,
        blank=True,
        db_comment="Funding programme, in the words of the source.",
    )
    category_scheme = models.CharField(
        _("category scheme"),
        max_length=50,
        blank=True,
        db_comment="Classification of the category, such as cpv.",
    )
    category_code = models.CharField(
        _("category code"),
        max_length=100,
        blank=True,
        db_comment="Type of works, only if the source states it.",
    )
    amounts = models.JSONField(
        _("amounts"),
        default=list,
        blank=True,
        db_comment="List of {kind, value, currency, with_tax}. A missing kind was not given: "
        "never show 0 for it.",
    )
    contractors = models.JSONField(
        _("contractors"),
        default=list,
        blank=True,
        db_comment="List of {name, scheme, code} of the companies chosen for the works. Empty if "
        "the source gives none.",
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("work")
        verbose_name_plural = _("works")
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
