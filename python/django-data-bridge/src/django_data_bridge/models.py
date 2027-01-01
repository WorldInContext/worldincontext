import hashlib
from typing import Any
from uuid import UUID

from django.db import models
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel


class PipelineQuerySet(models.QuerySet):
    def with_activity(self):
        """Add what ``schedule.Freshness`` needs to know about the runs."""
        failed = Q(runs__status=Run.Status.FAILED) & (
            Q(published_at=None) | Q(runs__finished_at__gt=F("published_at"))
        )
        own = Run.objects.filter(pipeline=OuterRef("pk")).order_by("-pk")
        succeeded = own.filter(status=Run.Status.SUCCEEDED)
        return self.annotate(
            running=Count("runs", filter=Q(runs__status=Run.Status.RUNNING)),
            queued=Count("runs", filter=Q(runs__status=Run.Status.QUEUED)),
            failures=Count("runs", filter=failed),
            failed_at=Max("runs__finished_at", filter=failed),
            cause=Subquery(own.filter(status=Run.Status.FAILED).values("cause")[:1]),
            #: How many facts the last success found. None if there was none.
            found=Subquery(
                succeeded.values(found=F("created") + F("updated") + F("unchanged"))[:1]
            ),
            last_status=Subquery(own.values("status")[:1]),
            is_automatic=Exists(Batch.objects.filter(reason=Batch.Reason.EVERYTHING)),
        )

    def with_troubles(self):
        """Add when the source stopped answering: the first failure, or the first use of a copy,
        since it last worked."""
        own = Run.objects.filter(pipeline=OuterRef("pk"))
        worked = Q(status=Run.Status.SUCCEEDED, source_error="")
        failed = Q(status=Run.Status.FAILED) | Q(status=Run.Status.SUCCEEDED) & ~Q(source_error="")
        return self.annotate(
            last_worked=Coalesce(Subquery(own.filter(worked).order_by("-pk").values("pk")[:1]), 0)
        ).annotate(
            troubled_since=Subquery(
                own.filter(failed, pk__gt=OuterRef("last_worked"))
                .order_by("pk")
                .values("finished_at")[:1]
            )
        )


class PipelineState(AuditedModel):
    """The database side of a pipeline declared in ``DATA_BRIDGE_PIPELINES``."""

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    #: Written first when publishing: it makes the runs of a pipeline take turns.
    published_at = models.DateTimeField(
        _("published at"),
        null=True,
        editable=False,
        db_comment="When a run last recorded its result.",
    )
    is_enabled = models.BooleanField(
        _("enabled"),
        default=True,
        db_default=True,
        help_text=_("Off, it is never imported, not even by “Load everything”. Its data stays."),
        db_comment="Chosen by an administrator.",
    )
    signature = models.CharField(
        max_length=64,
        blank=True,
        editable=False,
        db_comment="Digest of the declaration of the pipeline that recorded this result.",
    )
    copied_on = models.DateField(
        _("copy of"),
        null=True,
        editable=False,
        db_comment="Day of the copy that the result comes from, because the source could not be "
        "reached. Null if the source itself answered.",
    )
    refresh_days = models.PositiveSmallIntegerField(
        _("refresh every (days)"),
        null=True,
        blank=True,
        help_text=_("Leave empty for the rhythm of the pipeline. 0 stops the automatic refresh."),
        db_comment="Chosen by an administrator. Null for the rhythm declared in the code.",
    )

    alerted_at = models.DateTimeField(
        null=True,
        editable=False,
        db_comment="Last message that said it was broken. Null once it works again.",
    )

    # Any: the type checker does not see the methods that the manager takes from the queryset.
    objects: Any = PipelineQuerySet.as_manager()

    class Meta:
        verbose_name = _("pipeline")
        verbose_name_plural = _("pipelines")
        ordering = ["id"]
        permissions = [("run_pipeline", "Can run a pipeline")]

    def __str__(self):
        return self.name


def _snapshot_path(snapshot, filename):
    return f"data-bridge/{snapshot.provider}/{snapshot.sha256[:16]}/{filename}"


class Snapshot(AuditedModel):
    """A file exactly as the source published it, with the conditions for using it."""

    provider = models.CharField(_("provider"), max_length=100)
    version = models.CharField(_("version"), max_length=100, blank=True)
    url = models.URLField(_("url"), max_length=500)
    sha256 = models.CharField(_("sha256"), max_length=64)
    size = models.PositiveBigIntegerField(_("size"), db_comment="In bytes.")
    file = models.FileField(_("file"), upload_to=_snapshot_path, max_length=300)
    publisher = models.CharField(_("publisher"), max_length=200, blank=True)
    license = models.CharField(_("license"), max_length=200, blank=True)
    license_url = models.URLField(_("license url"), max_length=500, blank=True)
    citation = models.TextField(
        _("citation"), blank=True, db_comment="Credit to show with the data."
    )
    copied_on = models.DateField(
        _("copy of"),
        null=True,
        db_comment="Day when someone got this file from the source, before they added it by hand. "
        "Null if it was downloaded here.",
    )

    class Meta:
        verbose_name = _("snapshot")
        verbose_name_plural = _("snapshots")
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "sha256"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return f"{self.provider} {self.version}".strip()

    @property
    def day(self):
        """When the source had this content."""
        return self.copied_on or timezone.localdate(self.created_at)

    @property
    def has_file(self):
        return bool(self.file) and self.file.storage.exists(self.file.name)


class Batch(AuditedModel):
    """Pipelines requested together. All their runs are planned from the start, in order."""

    class Reason(models.TextChoices):
        EVERYTHING = "everything", _("load everything")
        SELECTION = "selection", _("requested pipelines")
        REFRESH = "refresh", _("automatic refresh")
        RETRY = "retry", _("retry of failed imports")

    reason = models.CharField(_("reason"), max_length=16, choices=Reason, default=Reason.SELECTION)

    class Meta:
        verbose_name = _("batch")
        verbose_name_plural = _("batches")
        ordering = ["-id"]

    def __str__(self):
        return f"#{self.pk} {self.get_reason_display()}"


class RunQuerySet(models.QuerySet):
    def pending(self):
        return self.filter(status__in=[Run.Status.QUEUED, Run.Status.RUNNING])


class Run(AuditedModel):
    """One execution of a pipeline. ``created_by`` says who asked for it."""

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        RUNNING = "running", _("Running")
        SUCCEEDED = "succeeded", _("Succeeded")
        FAILED = "failed", _("Failed")
        SKIPPED = "skipped", _("Skipped")

    class Cause(models.TextChoices):
        """Who can do something about a failure."""

        UNAVAILABLE = "unavailable", _("source unavailable")
        REFUSED = "refused", _("access refused")

    batch = models.ForeignKey(
        Batch, verbose_name=_("batch"), on_delete=models.CASCADE, null=True, related_name="runs"
    )
    is_requested = models.BooleanField(
        _("is requested"),
        default=True,
        db_comment="False if it only follows another run of the batch.",
    )
    pipeline = models.ForeignKey(
        PipelineState, verbose_name=_("pipeline"), on_delete=models.PROTECT, related_name="runs"
    )
    status = models.CharField(_("status"), max_length=16, choices=Status, default=Status.QUEUED)
    step = models.CharField(
        _("step"), max_length=200, blank=True, db_comment="What the run is doing, or did last."
    )
    allow_withdrawals = models.BooleanField(
        _("allow withdrawals"),
        default=False,
        db_comment="Whether the source may lose more facts than usual.",
    )
    snapshot = models.ForeignKey(
        Snapshot,
        verbose_name=_("snapshot"),
        on_delete=models.PROTECT,
        null=True,
        related_name="runs",
    )
    started_at = models.DateTimeField(_("started at"), null=True)
    finished_at = models.DateTimeField(_("finished at"), null=True)
    created = models.PositiveIntegerField(_("created"), default=0)
    updated = models.PositiveIntegerField(_("updated"), default=0)
    withdrawn = models.PositiveIntegerField(_("withdrawn"), default=0)
    unchanged = models.PositiveIntegerField(_("unchanged"), default=0)
    set_aside = models.PositiveIntegerField(
        _("set aside"), default=0, db_comment="Facts that could not be used: see the issues."
    )
    source_error = models.TextField(
        _("source error"),
        blank=True,
        db_comment="Why the source could not be reached, if a copy was used instead.",
    )
    error = models.TextField(_("error"), blank=True)
    cause = models.CharField(
        _("cause"),
        max_length=16,
        blank=True,
        choices=Cause,
        db_comment="Whether the failure comes from the source. Empty for any other reason.",
    )

    # Any: the type checker does not see the methods that the manager takes from the queryset.
    objects: Any = RunQuerySet.as_manager()

    class Meta:
        verbose_name = _("run")
        verbose_name_plural = _("runs")
        ordering = ["-id"]

    def __str__(self):
        return f"{self.pipeline} #{self.pk}"


class RunProgress(AuditedModel):
    """How far a run is in its current step.

    It is apart, and without a foreign key, because it is written while the run holds a
    transaction: nothing here may wait for it.
    """

    run_id = models.BigIntegerField(primary_key=True)
    done = models.PositiveIntegerField()
    total = models.PositiveIntegerField()
    step_started_at = models.DateTimeField()

    def __str__(self):
        return f"{self.done} of {self.total}"


def shorten(sha256):
    """The first 128 bits of a digest: two facts have no real chance of sharing them."""
    return UUID(hex=sha256[:32])


class RecordedFact(models.Model):
    """What a pipeline recorded for one fact, to find out later what changed.

    There are millions of them, so each byte counts. Digests are cut to 128 bits, which PostgreSQL
    stores in 16 bytes. There is no other identifier than the pipeline and the key, and no audit
    field: the run says when the fact was written, and who asked for it. The columns with a fixed
    size come first, because PostgreSQL would fill the gaps.
    """

    pk = models.CompositePrimaryKey("pipeline_id", "key_digest")
    pipeline = models.ForeignKey(
        PipelineState, on_delete=models.PROTECT, related_name="facts", db_index=False
    )
    run = models.ForeignKey(
        Run, on_delete=models.PROTECT, related_name="+", db_comment="Last run that wrote it."
    )
    key_digest = models.UUIDField(
        db_comment="Start of the SHA-256 of the key: databases compare texts differently."
    )
    fingerprint = models.UUIDField(db_comment="Start of the SHA-256 of the content.")
    key = models.TextField(db_comment="Identity of the fact in the source.")
    target = models.CharField(
        max_length=200, blank=True, db_comment="Where the sink wrote the fact."
    )

    def __str__(self):
        return self.key

    @staticmethod
    def digest(key):
        return shorten(hashlib.sha256(key.encode()).hexdigest())


class Issue(AuditedModel):
    """A fact that a run set aside, and why."""

    run = models.ForeignKey(
        Run, verbose_name=_("run"), on_delete=models.CASCADE, related_name="issues"
    )
    key = models.TextField(_("key"))
    reason = models.TextField(_("reason"))

    class Meta:
        verbose_name = _("issue")
        verbose_name_plural = _("issues")
        ordering = ["id"]

    def __str__(self):
        return self.key
