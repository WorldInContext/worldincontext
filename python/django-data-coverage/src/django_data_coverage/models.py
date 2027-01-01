from datetime import date, datetime
from functools import partial
from typing import Any

from django.db import models, router, transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel

from .signals import coverage_replaced


class Dataset(AuditedModel):
    """A set of data whose coverage is computed and replaced as a whole."""

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    source = models.CharField(
        _("source"),
        max_length=200,
        blank=True,
        db_comment="Who provides the data; empty if not stated.",
    )
    url = models.URLField(_("url"), max_length=500, blank=True)
    license = models.CharField(_("license"), max_length=200, blank=True)
    computed_at = models.DateTimeField(
        _("computed at"),
        null=True,
        editable=False,
        db_comment="When the coverage was last replaced; NULL if it never was.",
    )

    class Meta:
        verbose_name = _("dataset")
        verbose_name_plural = _("datasets")
        ordering = ["code"]

    def __str__(self):
        return self.name

    def replace_coverage(self, records):
        """Make ``records``, unsaved ``CoverageRecord`` objects, the whole coverage of this dataset.

        Call it after each publication, withdrawal or correction. An empty list withdraws
        everything. Readers see either the former coverage or the new one.
        """
        using = self._state.db or router.db_for_write(type(self), instance=self)
        records = list(records)
        for record in records:
            record.dataset = self
            record.clean_fields(exclude=["dataset"])
        now = timezone.now()
        with transaction.atomic(using=using):
            # Writing first locks the row, so that concurrent replacements take turns.
            if not Dataset.objects.using(using).filter(pk=self.pk).update(computed_at=now):
                raise Dataset.DoesNotExist("Save the dataset before its coverage.")
            CoverageRecord.objects.using(using).filter(dataset=self).delete()
            CoverageRecord.objects.using(using).bulk_create(records, batch_size=1000)
            transaction.on_commit(
                partial(coverage_replaced.send_robust, sender=Dataset, dataset=self, using=using),
                using=using,
            )
        self.computed_at = now

    replace_coverage.alters_data = True  # type: ignore[attr-defined]


class Stage(models.TextChoices):
    """How far the data went. Only published data can open anything."""

    #: The source says it has the data; nothing was fetched.
    ANNOUNCED = "announced", _("Announced")
    COLLECTING = "collecting", _("Collecting")
    #: Stored here, not checked yet.
    INTEGRATED = "integrated", _("Integrated")
    #: Checked, not published yet.
    VALIDATED = "validated", _("Validated")
    PUBLISHED = "published", _("Published")


class CoverageQuerySet(models.QuerySet):
    def on(self, day):
        """Records whose period contains ``day``."""
        if not isinstance(day, date) or isinstance(day, datetime):
            raise TypeError("day must be a datetime.date, not a datetime.")
        return self.filter(
            Q(valid_from=None) | Q(valid_from__lte=day), Q(valid_to=None) | Q(valid_to__gt=day)
        )

    def visible_to(self, audiences=()):
        """Public records, and those reserved for one of ``audiences``."""
        return self.filter(audience__in=["", *audiences])


class CoverageRecord(AuditedModel):
    """A dataset covers a subject, in a domain, over a period.

    This is a projection computed from the data itself, never typed in: see
    ``Dataset.replace_coverage()``. Records may overlap.
    """

    # Withdrawing the coverage first tells the listeners of coverage_replaced.
    dataset = models.ForeignKey(
        Dataset, verbose_name=_("dataset"), on_delete=models.PROTECT, related_name="coverage"
    )
    domain = models.CharField(
        _("domain"),
        max_length=100,
        db_comment="Context of consultation, such as population or politics.",
    )
    subject_kind = models.CharField(
        _("subject kind"),
        max_length=100,
        db_comment="Type of thing covered, such as territory or sensor.",
    )
    subject_key = models.CharField(
        _("subject key"),
        max_length=200,
        db_comment="Stable identifier in the application that owns the subject.",
    )
    granularity = models.CharField(
        _("granularity"),
        max_length=100,
        blank=True,
        db_comment="Level of detail of the data, such as country or city; empty if irrelevant.",
    )
    valid_from = models.DateField(
        _("valid from"),
        null=True,
        blank=True,
        db_comment="First day covered; NULL if there is no limit.",
    )
    valid_to = models.DateField(
        _("valid to"),
        null=True,
        blank=True,
        db_comment="First day no longer covered; NULL if there is no limit.",
    )
    stage = models.CharField(
        _("stage"),
        max_length=16,
        choices=Stage,
        db_comment="Only published data can open anything.",
    )
    is_complete = models.BooleanField(
        _("is complete"),
        default=True,
        db_comment="False when part of the expected data is missing.",
    )
    expires_at = models.DateTimeField(
        _("expires at"),
        null=True,
        blank=True,
        db_comment="When the data becomes stale; NULL if it never does.",
    )
    audience = models.CharField(
        _("audience"),
        max_length=100,
        blank=True,
        db_comment="Who may know that this data exists; empty for everyone.",
    )

    # Any: the type checker does not see the methods that the manager takes from the queryset.
    objects: Any = CoverageQuerySet.as_manager()

    class Meta:
        verbose_name = _("coverage record")
        verbose_name_plural = _("coverage records")
        ordering = ["domain", "subject_kind", "subject_key", "valid_from", "id"]
        indexes = [
            models.Index(fields=["domain", "subject_kind", "subject_key"]),
            # For all that is known of a subject, whatever the domain.
            models.Index(fields=["subject_kind", "subject_key", "domain"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(valid_from=None) | Q(valid_to=None) | Q(valid_from__lt=F("valid_to")),
                name="%(app_label)s_%(class)s_period",
                violation_error_message="The period must end after it starts.",
            ),
            models.CheckConstraint(
                condition=Q(stage__in=Stage.values), name="%(app_label)s_%(class)s_stage"
            ),
        ]

    def __str__(self):
        start, end = self.valid_from or "", self.valid_to or ""
        return f"{self.domain} / {self.subject_kind} {self.subject_key} [{start}..{end})"


class CoveragePolicy(AuditedModel):
    """What published data allows in a domain. Without any policy, nothing opens.

    Several policies may grant the same capability: one is enough.
    """

    domain = models.CharField(_("domain"), max_length=100)
    capability = models.CharField(
        _("capability"),
        max_length=100,
        db_comment="Action allowed, such as open_profile or navigate_children.",
    )
    granularity = models.CharField(
        _("granularity"),
        max_length=100,
        blank=True,
        db_comment="Level of detail required; empty for any.",
    )
    accepts_partial = models.BooleanField(
        _("accepts partial"), default=False, db_comment="Whether incomplete data is enough."
    )
    accepts_stale = models.BooleanField(
        _("accepts stale"), default=False, db_comment="Whether stale data is enough."
    )

    class Meta:
        verbose_name = _("coverage policy")
        verbose_name_plural = _("coverage policies")
        ordering = ["domain", "capability", "granularity"]
        constraints = [
            models.UniqueConstraint(
                fields=["domain", "capability", "granularity"],
                name="%(app_label)s_%(class)s_unique",
            )
        ]

    def __str__(self):
        return f"{self.domain}: {self.capability}"


class Authority(models.TextChoices):
    """Who speaks through a dataset, from the first to the last to be believed."""

    #: The body in charge of this data for this subject, such as a national statistics office.
    OFFICIAL = "official", _("Official")
    INTERNATIONAL = "international", _("International")
    #: Research and collaborative projects.
    COMMUNITY = "community", _("Community")


class Role(models.TextChoices):
    """What a dataset is used for, next to the others."""

    #: The one to show first. The others never change what it says.
    REFERENCE = "reference", _("Reference")
    #: Adds what the reference lacks.
    ENRICHMENT = "enrichment", _("Enrichment")
    #: Is compared with the reference, to find mistakes.
    VALIDATION = "validation", _("Validation")


class SourceRule(AuditedModel):
    """The place of a dataset among those of a domain, for one subject or for all.

    The best placed of the datasets that have something to say is the reference: a dataset that
    validates one subject can be the reference of another, which has no official source. A rule
    for one subject replaces, for it, the general rule of the same dataset. See
    ``SourceRanking``.
    """

    dataset = models.ForeignKey(
        Dataset, verbose_name=_("dataset"), on_delete=models.CASCADE, related_name="rules"
    )
    domain = models.CharField(
        _("domain"),
        max_length=100,
        db_comment="Type of data, as in the coverage: population, borders.",
    )
    subject_kind = models.CharField(
        _("subject kind"), max_length=100, db_comment="As in the coverage."
    )
    subject_key = models.CharField(
        _("subject key"),
        max_length=200,
        blank=True,
        db_comment="As in the coverage; empty for every subject.",
    )
    authority = models.CharField(
        _("authority"), max_length=16, choices=Authority, db_comment="Official sources come first."
    )
    position = models.SmallIntegerField(
        _("position"),
        default=0,
        help_text=_(
            "Leave 0 to follow the authority. A smaller number comes before every "
            "authority, a larger one after."
        ),
        db_comment="Compared before the authority; the smallest comes first.",
    )
    support = models.CharField(
        _("support"),
        max_length=16,
        choices=[choice for choice in Role.choices if choice[0] != Role.REFERENCE],
        default=Role.ENRICHMENT,
        help_text=_("What the dataset is used for when another one is the reference."),
        db_comment="Role of the dataset when another one is the reference.",
    )
    note = models.CharField(
        _("note"),
        max_length=300,
        blank=True,
        help_text=_("For the other administrators: which subject it is, why this authority."),
        db_comment="For the back office only.",
    )

    class Meta:
        verbose_name = _("source rule")
        verbose_name_plural = _("source rules")
        ordering = ["domain", "subject_kind", "subject_key", "position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["dataset", "domain", "subject_kind", "subject_key"],
                name="%(app_label)s_%(class)s_unique",
            ),
            models.CheckConstraint(
                condition=Q(authority__in=Authority.values),
                name="%(app_label)s_%(class)s_authority",
            ),
            models.CheckConstraint(
                condition=Q(support__in=[Role.ENRICHMENT, Role.VALIDATION]),
                name="%(app_label)s_%(class)s_support",
            ),
        ]

    def __str__(self):
        return f"{self.domain} / {self.subject_kind} {self.subject_key or '*'}: {self.dataset}"


class CoverageGap(AuditedModel):
    """Data that was expected and that no dataset has published. See ``gaps.missing_periods``.

    It is computed, and grants nothing: it only shows what is left to find.
    """

    domain = models.CharField(_("domain"), max_length=100, db_comment="As in the coverage.")
    subject_kind = models.CharField(
        _("subject kind"), max_length=100, db_comment="As in the coverage."
    )
    subject_key = models.CharField(
        _("subject key"), max_length=200, db_comment="As in the coverage."
    )
    label = models.CharField(
        _("label"),
        max_length=300,
        blank=True,
        db_comment="Name of the subject, for the back office only.",
    )
    valid_from = models.DateField(
        _("valid from"), null=True, blank=True, db_comment="First day without data."
    )
    valid_to = models.DateField(
        _("valid to"),
        null=True,
        blank=True,
        db_comment="First day with data again; NULL if still missing.",
    )

    class Meta:
        verbose_name = _("coverage gap")
        verbose_name_plural = _("coverage gaps")
        ordering = ["domain", "label", "valid_from", "id"]
        indexes = [models.Index(fields=["domain", "subject_kind", "subject_key"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(valid_from=None) | Q(valid_to=None) | Q(valid_from__lt=F("valid_to")),
                name="%(app_label)s_%(class)s_period",
                violation_error_message="The period must end after it starts.",
            ),
        ]

    def __str__(self):
        start, end = self.valid_from or "", self.valid_to or ""
        return f"{self.domain} / {self.label or self.subject_key} [{start}..{end})"
