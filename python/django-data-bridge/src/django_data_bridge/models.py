import hashlib

from django.db import models

from .audit import AuditedModel


class PipelineState(AuditedModel):
    """The database side of a pipeline declared in ``DATA_BRIDGE_PIPELINES``."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    #: Written first when publishing: it makes the runs of a pipeline take turns.
    published_at = models.DateTimeField(
        null=True, editable=False, db_comment="When a run last recorded its result."
    )

    class Meta:
        verbose_name = "pipeline"
        ordering = ["id"]
        permissions = [("run_pipeline", "Can run a pipeline")]

    def __str__(self):
        return self.name


def _snapshot_path(snapshot, filename):
    return f"data-bridge/{snapshot.provider}/{snapshot.sha256[:16]}/{filename}"


class Snapshot(AuditedModel):
    """A file exactly as the source published it, with the conditions for using it."""

    provider = models.CharField(max_length=100)
    version = models.CharField(max_length=100, blank=True)
    url = models.URLField(max_length=500)
    sha256 = models.CharField(max_length=64)
    size = models.PositiveBigIntegerField(db_comment="In bytes.")
    file = models.FileField(upload_to=_snapshot_path, max_length=300)
    publisher = models.CharField(max_length=200, blank=True)
    license = models.CharField(max_length=200, blank=True)
    license_url = models.URLField(max_length=500, blank=True)
    citation = models.TextField(blank=True, db_comment="Credit to show with the data.")

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "sha256"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return f"{self.provider} {self.version}".strip()


class Run(AuditedModel):
    """One execution of a pipeline. ``created_by`` says who asked for it."""

    class Status(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    pipeline = models.ForeignKey(PipelineState, on_delete=models.PROTECT, related_name="runs")
    status = models.CharField(max_length=16, choices=Status, default=Status.QUEUED)
    step = models.CharField(
        max_length=200, blank=True, db_comment="What the run is doing, or did last."
    )
    allow_withdrawals = models.BooleanField(
        default=False, db_comment="Whether the source may lose more facts than usual."
    )
    snapshot = models.ForeignKey(Snapshot, on_delete=models.PROTECT, null=True, related_name="runs")
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    created = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    withdrawn = models.PositiveIntegerField(default=0)
    unchanged = models.PositiveIntegerField(default=0)
    set_aside = models.PositiveIntegerField(
        default=0, db_comment="Facts that could not be used: see the issues."
    )
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.pipeline} #{self.pk}"


class RecordedFact(AuditedModel):
    """What a pipeline recorded for one fact, to find out later what changed."""

    pipeline = models.ForeignKey(PipelineState, on_delete=models.PROTECT, related_name="facts")
    key = models.TextField(db_comment="Identity of the fact in the source.")
    key_digest = models.CharField(
        max_length=64, db_comment="SHA-256 of the key: databases compare texts differently."
    )
    fingerprint = models.CharField(max_length=64, db_comment="Digest of the content.")
    target = models.CharField(
        max_length=200, blank=True, db_comment="Where the sink wrote the fact."
    )
    run = models.ForeignKey(
        Run, on_delete=models.PROTECT, related_name="+", db_comment="Last run that wrote it."
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["pipeline", "key_digest"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return self.key

    @staticmethod
    def digest(key):
        return hashlib.sha256(key.encode()).hexdigest()


class Issue(AuditedModel):
    """A fact that a run set aside, and why."""

    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name="issues")
    key = models.TextField()
    reason = models.TextField()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.key
