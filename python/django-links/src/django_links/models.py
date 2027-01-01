from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django_temporal_core import OnePerPeriod
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord


class Kind(AuditedModel):
    """What a link means: a membership, a sanction, sales, refugees.

    The project using this library declares the ones it needs.
    """

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(
        _("name"), max_length=200, db_comment="Seen from the origin, such as: Exports to."
    )
    reverse_name = models.CharField(
        _("reverse name"),
        max_length=200,
        db_comment="Seen from the destination, such as: Imports from.",
    )
    description = models.TextField(_("description"), blank=True)
    theme = models.CharField(
        _("theme"),
        max_length=100,
        blank=True,
        db_comment="Title shared by several kinds, such as: Trade.",
    )
    unit = models.CharField(
        _("unit"),
        max_length=50,
        blank=True,
        db_comment="What the values count, such as USD or person. Empty for links without a value.",
    )
    keeps_each_last = models.BooleanField(
        _("keeps each last"),
        default=False,
        db_default=False,
        db_comment="Whether each link shows its own last value, such as the fortune of a person, "
        "and not only those of the last period. Their years can differ: never add them.",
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


class Party(AuditedModel):
    """One end of a link: a country, an organization, a company.

    ``key`` is its stable identifier in the application that owns it. This package never
    resolves it, so it depends on none of those applications.
    """

    kind = models.CharField(
        _("kind"), max_length=100, db_comment="Type of thing, such as territory."
    )
    key = models.CharField(
        _("key"),
        max_length=200,
        db_comment="Stable identifier in the application that owns the party.",
    )
    label = models.CharField(
        _("label"),
        max_length=300,
        db_comment="Name to show when the application has no better one.",
    )

    class Meta:
        verbose_name = _("party")
        ordering = ["kind", "label"]
        verbose_name_plural = _("parties")
        constraints = [
            models.UniqueConstraint(fields=["kind", "key"], name="%(app_label)s_%(class)s_unique")
        ]

    def __str__(self):
        return f"{self.label} ({self.kind})"


class Link(VersionedRecord):
    """One version of what a source says about a link from one party to another.

    ``valid`` is how long the link lasts or, with a value, the period or the day that the value
    is about. Use ``correct()`` when the source revises it.
    """

    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="links"
    )
    kind = models.ForeignKey(
        Kind, verbose_name=_("kind"), on_delete=models.PROTECT, related_name="links"
    )
    # The indexes below start with these two.
    origin = models.ForeignKey(
        Party,
        verbose_name=_("origin"),
        on_delete=models.PROTECT,
        related_name="links_out",
        db_index=False,
    )
    destination = models.ForeignKey(
        Party,
        verbose_name=_("destination"),
        on_delete=models.PROTECT,
        related_name="links_in",
        db_index=False,
    )
    code = models.CharField(
        _("code"),
        max_length=100,
        blank=True,
        db_comment="In the source, to tell apart two links of the same kind and period.",
    )
    title = models.CharField(
        _("title"),
        max_length=500,
        blank=True,
        db_comment="In the words of the source. Often empty.",
    )
    value = models.BigIntegerField(
        _("value"),
        null=True,
        blank=True,
        db_comment="In the unit of the kind; NULL exactly when the kind has none. It can be "
        "negative, such as an aid that is paid back.",
    )
    evidence = models.URLField(
        _("evidence"), max_length=500, blank=True, db_comment="A page that shows this very link."
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("link")
        verbose_name_plural = _("links")
        indexes = [
            *VersionedRecord.Meta.indexes,
            # Every new link is compared with those that have the same two ends.
            models.Index(
                fields=["origin", "destination", "kind", "valid_from_earliest"],
                name="django_links_out",
            ),
            models.Index(
                fields=["destination", "kind", "valid_from_earliest"], name="django_links_in"
            ),
        ]
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=~Q(origin=F("destination")), name="%(app_label)s_%(class)s_two_parties"
            ),
            OnePerPeriod(
                fields=["origin", "destination", "kind", "source", "code"],
                name="%(app_label)s_%(class)s_one_per_period",
                violation_error_message="This source already has this link for this period.",
            ),
        ]

    def __str__(self):
        return f"{self.origin.label} → {self.destination.label}: {self.kind}"

    def clean(self):
        super().clean()
        if self.kind_id and (self.value is None) == bool(self.kind.unit):
            raise ValidationError({"value": value_problem(self.kind.unit)})


def value_problem(unit):
    """What to say of a value that does not match the unit of its kind."""
    return (
        gettext("A value in %(unit)s is needed.") % {"unit": unit}
        if unit
        else gettext("Links of this kind have no value.")
    )
