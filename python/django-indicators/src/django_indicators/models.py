import hashlib
import json

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django_temporal_core import ImmutableHistoryError, OnePerPeriod
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord

from . import scales
from .fields import DecimalsField, ExactDecimalField


class Unit(AuditedModel):
    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    symbol = models.CharField(_("symbol"), max_length=20, blank=True)

    class Meta:
        verbose_name = _("unit")
        verbose_name_plural = _("units")
        ordering = ["code"]

    def __str__(self):
        return self.name


class Dimension(AuditedModel):
    """An axis along which an indicator can be broken down, such as sex or age group."""

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)

    class Meta:
        verbose_name = _("dimension")
        verbose_name_plural = _("dimensions")
        ordering = ["code"]

    def __str__(self):
        return self.name


class DimensionValue(AuditedModel):
    dimension = models.ForeignKey(
        Dimension, verbose_name=_("dimension"), on_delete=models.PROTECT, related_name="values"
    )
    code = models.CharField(_("code"), max_length=100)
    name = models.CharField(_("name"), max_length=200)

    class Meta:
        verbose_name = _("dimension value")
        verbose_name_plural = _("dimension values")
        ordering = ["dimension", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["dimension", "code"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return f"{self.dimension}: {self.name}"


class IndicatorDefinition(AuditedModel):
    """What is measured. How it is measured belongs to ``MethodVersion``."""

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    definition = models.TextField(_("definition"), blank=True)
    dimensions = models.ManyToManyField(
        Dimension, verbose_name=_("dimensions"), blank=True, related_name="indicators"
    )

    class Meta:
        verbose_name = _("indicator definition")
        verbose_name_plural = _("indicator definitions")
        ordering = ["code"]

    def __str__(self):
        return self.name


class MethodVersion(AuditedModel):
    """One version of a way of measuring. A new version is a new row."""

    code = models.CharField(_("code"), max_length=100)
    version = models.CharField(_("version"), max_length=50)
    description = models.TextField(_("description"), blank=True)
    url = models.URLField(_("url"), max_length=500, blank=True)

    class Meta:
        verbose_name = _("method version")
        verbose_name_plural = _("method versions")
        ordering = ["code", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["code", "version"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return f"{self.code} {self.version}"


class Subject(AuditedModel):
    """What the figures are about: a territory, a machine, a hospital.

    ``key`` is the stable identifier of the thing in the application that owns it. This
    package never resolves it, so it depends on none of those applications.
    """

    kind = models.CharField(
        _("kind"), max_length=100, db_comment="Type of thing, such as territory."
    )
    key = models.CharField(
        _("key"),
        max_length=200,
        db_comment="Stable identifier in the application that owns the subject.",
    )
    label = models.CharField(
        _("label"),
        max_length=200,
        db_comment="Display help for the back office, not an authoritative name.",
    )

    class Meta:
        verbose_name = _("subject")
        verbose_name_plural = _("subjects")
        ordering = ["kind", "label"]
        constraints = [
            models.UniqueConstraint(fields=["kind", "key"], name="%(app_label)s_%(class)s_unique")
        ]

    def __str__(self):
        return f"{self.label} ({self.kind})"


class Series(AuditedModel):
    """Observations that differ only by their period.

    Every field is part of the identity, so a series cannot be edited: that would change
    the meaning of figures already recorded.
    """

    indicator = models.ForeignKey(
        IndicatorDefinition,
        verbose_name=_("indicator"),
        on_delete=models.PROTECT,
        related_name="series",
    )
    subject = models.ForeignKey(
        Subject, verbose_name=_("subject"), on_delete=models.PROTECT, related_name="series"
    )
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="series"
    )
    unit = models.ForeignKey(
        Unit, verbose_name=_("unit"), on_delete=models.PROTECT, related_name="series"
    )
    population = models.CharField(
        _("population"),
        max_length=300,
        blank=True,
        db_comment="Statistical population covered, as stated by the source; empty if not stated.",
    )
    dimensions = models.JSONField(
        _("dimensions"),
        default=dict,
        blank=True,
        db_comment="Dimension code to value code; {} is the total, without breakdown.",
    )
    dimensions_key = models.CharField(
        _("dimensions key"),
        max_length=64,
        editable=False,
        db_comment="SHA-256 of the dimensions, since not every database can index JSON.",
    )

    class Meta:
        verbose_name = _("series")
        verbose_name_plural = _("series")
        ordering = ["indicator", "subject", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["indicator", "subject", "source", "unit", "population", "dimensions_key"],
                name="%(app_label)s_%(class)s_unique",
            ),
            # save() computes the key; without it, duplicates would go unnoticed.
            models.CheckConstraint(
                condition=~Q(dimensions_key=""), name="%(app_label)s_%(class)s_has_key"
            ),
        ]

    def __str__(self):
        breakdown = ", ".join(f"{k}={v}" for k, v in sorted(self.dimensions.items()))
        return " / ".join(
            filter(None, [str(self.indicator), str(self.subject), breakdown, str(self.source)])
        )

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableHistoryError("A series cannot be edited: create another one.")
        self.clean()
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def validate_constraints(self, exclude=None):
        # Forms exclude the key because they do not show it, but clean() has computed it.
        super().validate_constraints(exclude=set(exclude or ()) - {"dimensions_key"})

    def clean(self):
        super().clean()
        if not isinstance(self.dimensions, dict):
            raise ValidationError({"dimensions": _("Must map dimension codes to value codes.")})
        canonical = json.dumps(self.dimensions, sort_keys=True, separators=(",", ":"))
        self.dimensions_key = hashlib.sha256(canonical.encode()).hexdigest()
        if self.indicator_id is None:
            return
        for dimension, value in self.dimensions.items():
            if not DimensionValue.objects.filter(
                dimension__indicators=self.indicator_id, dimension__code=dimension, code=str(value)
            ).exists():
                raise ValidationError(
                    {
                        "dimensions": _(
                            "%(dimension)s=%(value)s is not declared for this indicator."
                        )
                        % {"dimension": dimension, "value": value}
                    }
                )


class ObservationStatus(models.TextChoices):
    """How to read a figure or, for the last four, why there is none."""

    REPORTED = "reported", _("Reported")
    PROVISIONAL = "provisional", _("Provisional")
    ESTIMATED = "estimated", _("Estimated")
    FORECAST = "forecast", _("Forecast")
    #: The source leaves the figure empty without saying why.
    MISSING = "missing", _("Missing")
    NOT_APPLICABLE = "not_applicable", _("Not Applicable")
    NOT_COLLECTED = "not_collected", _("Not Collected")
    #: The figure exists but is withheld, for instance for confidentiality.
    SUPPRESSED = "suppressed", _("Suppressed")


_WITH_VALUE = [
    ObservationStatus.REPORTED,
    ObservationStatus.PROVISIONAL,
    ObservationStatus.ESTIMATED,
    ObservationStatus.FORECAST,
]
_WITHOUT_VALUE = [status for status in ObservationStatus if status not in _WITH_VALUE]


class Observation(VersionedRecord):
    """One figure of a series. ``valid`` is its reference period.

    Use ``correct()`` when the source revises the figure. Another period is another
    observation.
    """

    series = models.ForeignKey(
        Series, verbose_name=_("series"), on_delete=models.PROTECT, related_name="observations"
    )
    value = ExactDecimalField(
        _("value"),
        max_digits=38,
        decimal_places=12,
        null=True,
        blank=True,
        db_comment="NULL exactly when the status says there is no figure.",
    )
    value_decimals = DecimalsField(
        _("value decimals"),
        of="value",
        db_comment="Decimals of the value as published: 2 for 0.10.",
    )
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=ObservationStatus,
        default=ObservationStatus.REPORTED,
        db_comment="Quality of the figure, or reason for its absence.",
    )
    method = models.ForeignKey(
        MethodVersion,
        verbose_name=_("method"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="observations",
        db_comment="Version of the method used; NULL if not known.",
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("observation")
        verbose_name_plural = _("observations")
        constraints = [
            *VersionedRecord.Meta.constraints,
            models.CheckConstraint(
                condition=Q(status__in=_WITH_VALUE, value__isnull=False)
                | Q(status__in=_WITHOUT_VALUE, value__isnull=True),
                name="%(app_label)s_%(class)s_value_status",
                violation_error_message="The status does not match the presence of a value.",
            ),
            OnePerPeriod(
                fields=["series"],
                name="%(app_label)s_%(class)s_one_per_period",
                violation_error_message="This series already has a figure for this period.",
            ),
        ]

    def __str__(self):
        return f"{self.value if self.value is not None else self.get_status_display()}"

    @classmethod
    def from_db(cls, db, field_names, values, **options):  # fetch_mode, since Django 6.1
        instance = super().from_db(db, field_names, values, **options)
        loaded = instance.__dict__
        if loaded.get("value") is not None and loaded.get("value_decimals") is not None:
            instance.value = ExactDecimalField.restore(instance.value, instance.value_decimals)
        return instance


class Scale(models.TextChoices):
    """How the figures of an indicator are put into classes, each with its colour."""

    QUANTILES = scales.QUANTILES, _("As many figures in each class")
    EQUAL = scales.EQUAL, _("Classes of the same width")
    GROWING = scales.GROWING, _("Each class wider than the one before, for figures above 0")
    MANUAL = "manual", _("The limits typed below")


#: Written like this by save(), whatever the database.
_TOTAL_KEY = hashlib.sha256(b"{}").hexdigest()
_is_color = RegexValidator(r"^#[0-9a-fA-F]{6}\Z", "Write a colour like #2E9E5B.")


class IndicatorDisplay(AuditedModel):
    """How an application shows an indicator to its readers, and whether it does.

    The figures do not depend on it. An indicator without a display is not shown.
    """

    indicator = models.OneToOneField(
        IndicatorDefinition,
        verbose_name=_("indicator"),
        on_delete=models.CASCADE,
        related_name="display",
    )
    is_published = models.BooleanField(
        _("published"), default=False, help_text=_("Readers see the indicator and its figures.")
    )
    position = models.PositiveSmallIntegerField(
        _("order"), default=100, help_text=_("The smallest comes first, and is shown at the start.")
    )
    label = models.CharField(
        _("label"),
        max_length=200,
        blank=True,
        help_text=_("Name for the readers. Empty for the usual name."),
    )
    theme = models.CharField(
        _("theme"),
        max_length=100,
        blank=True,
        db_default="",
        help_text=_(
            "Readers find the indicators of a theme together. The themes follow the order "
            "of their first indicator."
        ),
    )
    unit = models.ForeignKey(
        Unit,
        verbose_name=_("unit"),
        on_delete=models.PROTECT,
        related_name="+",
        help_text=_(
            "Only the figures in this unit are compared on a map. Its symbol, or else its "
            "name, is written after them."
        ),
    )
    decimals = models.PositiveSmallIntegerField(
        _("decimals"),
        null=True,
        blank=True,
        validators=[MaxValueValidator(12)],
        help_text=_("Most decimals to show. Empty to show the figures as they were published."),
    )
    scale = models.CharField(_("scale"), max_length=16, choices=Scale, default=Scale.QUANTILES)
    classes = models.PositiveSmallIntegerField(
        _("number of colours"),
        default=6,
        validators=[MinValueValidator(2), MaxValueValidator(9)],
        help_text=_("Not used with typed limits."),
    )
    limits = models.CharField(
        _("limits"),
        max_length=300,
        blank=True,
        help_text=_(
            "Where each colour starts after the first one, such as: 50 60 70.5. "
            "Computed from the figures, unless the scale says that they are typed."
        ),
        db_comment="Increasing numbers separated by spaces; a class includes its limit.",
    )
    color = models.CharField(
        _("colour"),
        max_length=7,
        blank=True,
        validators=[_is_color],
        help_text=_("Colour of the highest figures, such as #2E9E5B. Empty for that of the theme."),
    )
    low_color = models.CharField(
        _("colour of the lowest figures"),
        max_length=7,
        blank=True,
        validators=[_is_color],
        help_text=_("For figures with two sides, such as a growth. They meet at 0."),
    )
    keeps_last = models.BooleanField(
        _("keeps the last figure"),
        default=True,
        db_default=True,
        help_text=_(
            "A map still shows the last known figure of a subject after its data ends. "
            "Untick it for what goes up and down quickly, such as an epidemic."
        ),
    )

    class Meta:
        verbose_name = _("display")
        verbose_name_plural = _("display")
        ordering = ["position", "indicator"]

    def __str__(self):
        return self.label or str(self.indicator)

    def clean(self):
        super().clean()
        if self.scale != Scale.MANUAL:
            return
        try:
            limits = scales.read_limits(self.limits)
        except (ArithmeticError, ValueError):
            limits = []
        if not 1 <= len(limits) <= 8:
            raise ValidationError(
                {"limits": _("Type 1 to 8 increasing numbers, separated by spaces: 50 60 70.5")}
            )

    def save(self, *args, **kwargs):
        self.limits = self._get_limits()
        super().save(*args, **kwargs)

    def refresh_limits(self):
        """Compute the limits again. Call it when the figures have changed."""
        if self.limits != self._get_limits():
            self.save()

    refresh_limits.alters_data = True  # type: ignore[attr-defined]

    def _get_limits(self):
        if self.scale == Scale.MANUAL:
            return " ".join(self.limits.split())
        # Of every period, so that a colour means the same on every date.
        figures = Observation.objects.current().filter(
            series__indicator=self.indicator_id,
            series__unit=self.unit_id,
            series__dimensions_key=_TOTAL_KEY,
            value__isnull=False,
        )
        values = figures.order_by().values_list("value", flat=True)
        return scales.write_limits(scales.compute_limits(values, self.scale, self.classes))


class SeriesComparison(AuditedModel):
    """What comparing a series with the one taken as reference has shown.

    It never changes a figure. See ``django_indicators.comparison``.
    """

    class Outcome(models.TextChoices):
        AGREEMENT = "agreement", _("Agreement")
        GAP = "gap", _("Gap")
        #: The two series do not measure the same thing, or never at the same time.
        NOT_COMPARABLE = "not_comparable", _("Not Comparable")

    reference = models.ForeignKey(
        Series, verbose_name=_("reference"), on_delete=models.CASCADE, related_name="comparisons"
    )
    other = models.ForeignKey(
        Series, verbose_name=_("other"), on_delete=models.CASCADE, related_name="+"
    )
    outcome = models.CharField(_("outcome"), max_length=16, choices=Outcome)
    detail = models.TextField(
        _("detail"), blank=True, db_comment="The gaps, or why nothing was compared."
    )
    compared = models.PositiveIntegerField(
        _("compared"), default=0, db_comment="Periods for which both series have a figure."
    )
    gaps = models.PositiveIntegerField(
        _("gaps"), default=0, db_comment="Periods beyond the tolerance."
    )
    largest_gap = models.DecimalField(
        _("largest gap"),
        max_digits=30,
        decimal_places=6,
        null=True,
        db_comment="Largest difference, as a share of the reference; NULL if nothing compared.",
    )
    is_reviewed = models.BooleanField(
        _("is reviewed"), default=False, db_comment="Whether someone looked at this result."
    )
    note = models.TextField(_("note"), blank=True, help_text=_("What the review concluded."))

    class Meta:
        verbose_name = _("series comparison")
        verbose_name_plural = _("series comparisons")
        ordering = ["reference", "other"]
        constraints = [
            models.UniqueConstraint(
                fields=["reference", "other"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return f"{self.reference} ↔ {self.other.source}"
