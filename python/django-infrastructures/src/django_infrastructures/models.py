from django.contrib.gis.db import models
from django.contrib.gis.db.models.functions import IsEmpty
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord


class Kind(AuditedModel):
    """What can be shown together: the roads, the airports, the power stations.

    The project using this library declares the ones it needs.
    """

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(
        _("name"), max_length=200, db_comment="In the plural, such as: Airports."
    )
    description = models.TextField(_("description"), blank=True)
    is_line = models.BooleanField(
        _("is line"), db_comment="Whether they are lines, such as roads, rather than points."
    )
    unit = models.CharField(
        _("unit"),
        max_length=50,
        blank=True,
        db_comment="What the sizes count, such as MW. Empty if the infrastructures have no size.",
    )
    position = models.PositiveSmallIntegerField(
        _("position"), default=0, db_comment="Order of display."
    )

    class Meta:
        verbose_name = _("kind")
        verbose_name_plural = _("kinds")
        ordering = ["position", "code"]

    def __str__(self):
        return self.name


class Category(AuditedModel):
    """A part of a kind, such as the nuclear power stations or the motorways."""

    kind = models.ForeignKey(
        Kind, verbose_name=_("kind"), on_delete=models.PROTECT, related_name="categories"
    )
    code = models.CharField(_("code"), max_length=100)
    name = models.CharField(
        _("name"), max_length=200, db_comment="Of one of them, such as: Nuclear."
    )
    position = models.PositiveSmallIntegerField(
        _("position"), default=0, db_comment="Order of display."
    )

    class Meta:
        verbose_name = _("category")
        ordering = ["kind", "position", "code"]
        verbose_name_plural = _("categories")
        constraints = [
            models.UniqueConstraint(fields=["kind", "code"], name="%(app_label)s_%(class)s_unique")
        ]

    def __str__(self):
        return f"{self.kind}: {self.name}"


class Infrastructure(VersionedRecord):
    """One version of what a source says about an infrastructure.

    ``valid`` goes from its opening to its closure. Many sources only say that it is there: its
    start is then unknown, and ``seen_on`` tells from which day it can be shown. Use
    ``correct()`` when the source revises it.
    """

    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="infrastructures"
    )
    category = models.ForeignKey(
        Category,
        verbose_name=_("category"),
        on_delete=models.PROTECT,
        related_name="infrastructures",
    )
    code = models.CharField(
        _("code"),
        max_length=100,
        blank=True,
        db_comment="In the source, or in its field. Empty if none.",
    )
    name = models.CharField(_("name"), max_length=300, blank=True, db_comment="Empty if not known.")
    place = models.CharField(
        _("place"), max_length=300, blank=True, db_comment="The town that it serves or where it is."
    )
    owner = models.CharField(
        _("owner"),
        max_length=300,
        blank=True,
        db_comment="In the words of the source. Empty if not known.",
    )
    size = models.DecimalField(
        _("size"),
        max_digits=14,
        decimal_places=3,
        null=True,
        blank=True,
        db_comment="In the unit of the kind; NULL if not known: never show 0.",
    )
    rank = models.PositiveSmallIntegerField(
        _("rank"),
        default=1,
        db_comment="1 for the most important ones, the only lines on a map of the world.",
    )
    shape = models.GeometryField(_("shape"), srid=4326, db_comment="A point or lines, in WGS 84.")
    seen_on = models.DateField(
        _("seen on"),
        null=True,
        blank=True,
        db_comment="A day on which the source says that it was there. Without a known start, "
        "never show it before.",
    )
    evidence = models.URLField(
        _("evidence"),
        max_length=500,
        blank=True,
        db_comment="A page about this very infrastructure.",
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("infrastructure")
        verbose_name_plural = _("infrastructures")
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=~Q(IsEmpty("shape")), name="%(app_label)s_%(class)s_drawn"
            ),
            models.CheckConstraint(
                condition=Q(size__isnull=True) | Q(size__gt=0), name="%(app_label)s_%(class)s_size"
            ),
            # Otherwise nothing says when it can be shown.
            models.CheckConstraint(
                condition=~Q(valid_from_precision="unknown") | Q(seen_on__isnull=False),
                name="%(app_label)s_%(class)s_seen",
            ),
        ]

    def __str__(self):
        return self.name or f"{self.category} {self.code}".strip()

    def clean(self):
        super().clean()
        if self.category_id and self.shape:
            kind = self.category.kind
            if reason := problem(kind.is_line, kind.unit, self.shape.geom_type, self.size):
                raise ValidationError(reason)


def problem(is_line, unit, geom_type, size):
    """Why a shape and a size do not suit a kind, or an empty string."""
    wanted = ("LineString", "MultiLineString") if is_line else ("Point",)
    if geom_type not in wanted:
        return gettext("The shape must be a %(values)s, not a %(geom_type)s.") % {
            "values": " or a ".join(wanted),
            "geom_type": geom_type,
        }
    if size is not None and not unit:
        return gettext("Infrastructures of this kind have no size.")
    return ""
