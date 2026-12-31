from django.db import models
from django.db.models import F, Q
from django_temporal_core import NoCertainOverlap
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord
from django_temporal_core.sources import SourceModel

_UNIQUE = "%(app_label)s_%(class)s_unique"


def _ends_after_start(start, end, name):
    return models.CheckConstraint(
        condition=Q(**{f"{end}__isnull": True})
        | Q(**{f"{start}__isnull": True})
        | Q(**{f"{end}__gte": F(start)}),
        name=f"%(app_label)s_%(class)s_{name}",
    )


class Source(SourceModel):
    """A published dataset, precise enough for a reader to find the facts again."""


class Chamber(AuditedModel):
    """An assembly that sits and votes: a house of parliament, a congress, a council."""

    class Layout(models.TextChoices):
        """How the seats of its room are set out."""

        SEMICIRCLE = "semicircle"
        BENCHES = "benches", "two sides that face each other"
        HORSESHOE = "horseshoe"
        CIRCLE = "circle"
        ROWS = "rows", "rows that face the chair"

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    place_kind = models.CharField(
        max_length=100, blank=True, db_comment="Type of the place it represents, as territory."
    )
    place_key = models.CharField(
        max_length=200,
        blank=True,
        db_comment="Stable identifier in the application that owns the place.",
    )
    timezone = models.CharField(
        max_length=64, default="UTC", db_comment="IANA name, to show the times of its sittings."
    )
    layout = models.CharField(
        max_length=16,
        choices=Layout,
        blank=True,
        db_comment="How the seats of its room are set out. Empty if it is not known.",
    )
    url = models.URLField(max_length=500, blank=True)

    class Meta:
        ordering = ["code"]
        indexes = [models.Index(fields=["place_kind", "place_key"])]

    def __str__(self):
        return self.name


class Legislature(AuditedModel):
    """The period between two general renewals of a chamber."""

    chamber = models.ForeignKey(Chamber, on_delete=models.PROTECT, related_name="legislatures")
    code = models.CharField(max_length=100)
    name = models.CharField(max_length=200)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True, db_comment="Last day; NULL if current.")

    class Meta:
        ordering = ["chamber", "-starts_on", "code"]
        constraints = [
            models.UniqueConstraint(fields=["chamber", "code"], name=_UNIQUE),
            _ends_after_start("starts_on", "ends_on", "dates"),
        ]

    def __str__(self):
        return self.name


class Group(AuditedModel):
    """Members of a legislature who sit together. A group that changes its name is another one."""

    legislature = models.ForeignKey(Legislature, on_delete=models.PROTECT, related_name="groups")
    code = models.CharField(max_length=100)
    name = models.CharField(max_length=300)
    short_name = models.CharField(max_length=50, blank=True)
    color = models.CharField(
        max_length=7, blank=True, db_comment="#rrggbb published by the source, or empty."
    )
    place = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        db_comment="Where its members sit, from left to right: 1 is the leftmost group. "
        "NULL if it is not known, or if they do not sit together.",
    )
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True, db_comment="Last day; NULL if current.")

    class Meta:
        ordering = ["legislature", "name"]
        constraints = [
            models.UniqueConstraint(fields=["legislature", "code"], name=_UNIQUE),
            _ends_after_start("starts_on", "ends_on", "dates"),
        ]

    def __str__(self):
        return self.short_name or self.name


class Participant(AuditedModel):
    """Someone who votes or speaks, by an identifier of the application that owns the people.

    This package never resolves it, so it depends on no model of people.
    """

    scheme = models.CharField(max_length=100, db_comment="Who gives the code.")
    code = models.CharField(max_length=200)
    name = models.CharField(
        max_length=200, db_comment="Name given by the source, to be shown with the votes."
    )

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["scheme", "code"], name=_UNIQUE)]

    def __str__(self):
        return self.name


class Text(AuditedModel):
    """What a chamber examines: a bill, a resolution, a budget. It may become a law."""

    class Status(models.TextChoices):
        PENDING = "pending"
        ENACTED = "enacted", "became a law"
        #: Such as a resolution, that never becomes a law.
        ADOPTED = "adopted"
        REJECTED = "rejected"
        WITHDRAWN = "withdrawn"
        LAPSED = "lapsed"

    chamber = models.ForeignKey(Chamber, on_delete=models.PROTECT, related_name="texts")
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=100)
    title = models.TextField()
    kind = models.CharField(max_length=200, blank=True, db_comment="In the words of the source.")
    opened_on = models.DateField(null=True, blank=True)
    url = models.URLField(max_length=500, blank=True)
    status = models.CharField(
        max_length=16, choices=Status, blank=True, db_comment="Empty if the source does not say."
    )
    law_number = models.CharField(
        max_length=100, blank=True, db_comment="Official number of the law that it became."
    )
    summary = models.TextField(
        blank=True, db_comment="What it does, in the words of the source. Plain text."
    )
    document_url = models.URLField(
        max_length=500, blank=True, db_comment="The whole text, in its last known version."
    )
    same_as = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="others",
        db_comment="The same text, followed by another chamber: that one is the one to show.",
    )

    class Meta:
        ordering = ["-opened_on", "-pk"]
        constraints = [models.UniqueConstraint(fields=["chamber", "code"], name=_UNIQUE)]

    def __str__(self):
        return self.title[:200]


class TextStep(AuditedModel):
    """One moment of the life of a text, in any chamber or outside of them."""

    class Kind(models.TextChoices):
        INTRODUCED = "introduced", "introduced or sent to a chamber"
        COMMITTEE = "committee"
        ADOPTED = "adopted"
        REJECTED = "rejected"
        WITHDRAWN = "withdrawn"
        #: By a court, or by whoever checks that it follows the constitution.
        REVIEW = "review"
        VETOED = "vetoed"
        ENACTED = "enacted", "signed: it is a law"
        PUBLISHED = "published"
        #: A law has several when its parts do not all apply from the same day.
        IN_FORCE = "in_force", "applies from this day"
        OTHER = "other"

    text = models.ForeignKey(Text, on_delete=models.CASCADE, related_name="steps")
    #: It can be another one than the source of the text, such as an official journal.
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="+")
    position = models.PositiveIntegerField()
    happened_on = models.DateField()
    kind = models.CharField(max_length=16, choices=Kind, default=Kind.OTHER)
    title = models.CharField(max_length=500)
    body = models.CharField(max_length=200, blank=True, db_comment="Who did it, such as a chamber.")
    stage = models.CharField(max_length=200, blank=True, db_comment="Such as the second reading.")
    detail = models.TextField(blank=True, db_comment="In the words of the source.")
    url = models.URLField(max_length=500, blank=True)

    class Meta:
        ordering = ["text", "position"]
        indexes = [models.Index(fields=["kind", "happened_on"])]
        constraints = [models.UniqueConstraint(fields=["text", "position"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.happened_on} {self.title}"


class Sitting(AuditedModel):
    """A meeting of a chamber or of one of its committees, planned or held."""

    class Kind(models.TextChoices):
        PLENARY = "plenary"
        COMMITTEE = "committee"
        OTHER = "other"

    class Status(models.TextChoices):
        PLANNED = "planned"
        CONFIRMED = "confirmed"
        CANCELLED = "cancelled"

    chamber = models.ForeignKey(Chamber, on_delete=models.PROTECT, related_name="sittings")
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=100)
    kind = models.CharField(max_length=16, choices=Kind, default=Kind.PLENARY)
    title = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    time_known = models.BooleanField(
        default=True,
        db_comment="False: the source only gives the day, and starts_at is noon there.",
    )
    ends_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status,
        default=Status.PLANNED,
        db_comment="What the agenda says. It does not say that the sitting is under way.",
    )
    room = models.CharField(max_length=300, blank=True)
    url = models.URLField(max_length=500, blank=True)

    class Meta:
        ordering = ["-starts_at", "-pk"]
        indexes = [models.Index(fields=["chamber", "starts_at"])]
        constraints = [
            models.UniqueConstraint(fields=["chamber", "code"], name=_UNIQUE),
            _ends_after_start("starts_at", "ends_at", "times"),
        ]

    def __str__(self):
        return f"{self.title[:200] or self.get_kind_display()} ({self.starts_at:%Y-%m-%d})"


class AgendaItem(AuditedModel):
    """One point of the agenda of a sitting."""

    sitting = models.ForeignKey(Sitting, on_delete=models.CASCADE, related_name="agenda")
    position = models.PositiveIntegerField()
    title = models.TextField()
    text = models.ForeignKey(
        Text, null=True, blank=True, on_delete=models.SET_NULL, related_name="agenda_items"
    )

    class Meta:
        ordering = ["sitting", "position"]
        constraints = [models.UniqueConstraint(fields=["sitting", "position"], name=_UNIQUE)]

    def __str__(self):
        return self.title[:200]


class Speech(AuditedModel):
    """One passage of the official report of a sitting, in its order."""

    sitting = models.ForeignKey(Sitting, on_delete=models.CASCADE, related_name="speeches")
    position = models.PositiveIntegerField()
    participant = models.ForeignKey(
        Participant,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="speeches",
        db_comment="NULL for a title, or for someone that the report does not identify.",
    )
    speaker = models.CharField(max_length=300, blank=True, db_comment="As the report names them.")
    heading = models.TextField(blank=True, db_comment="What was being discussed.")
    content = models.TextField()

    class Meta:
        verbose_name_plural = "speeches"
        ordering = ["sitting", "position"]
        constraints = [models.UniqueConstraint(fields=["sitting", "position"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.speaker}: {self.content[:80]}"


class Position(models.TextChoices):
    FOR = "for"
    AGAINST = "against"
    ABSTENTION = "abstention"
    #: Counted by the source as not taking part, for a stated reason or not.
    NOT_VOTING = "not_voting"


class Ballot(VersionedRecord):
    """A vote of a chamber and its result. ``valid`` is the day it was held.

    A ballot that the source corrects is a new version, with its own votes: what was published
    before stays readable.
    """

    class Outcome(models.TextChoices):
        ADOPTED = "adopted"
        REJECTED = "rejected"
        UNKNOWN = "unknown"

    class Detail(models.TextChoices):
        #: Every member who took part is listed.
        FULL = "full"
        #: Only those who did not follow their group are listed.
        DISSENTERS = "dissenters"
        NONE = "none"

    legislature = models.ForeignKey(Legislature, on_delete=models.PROTECT, related_name="ballots")
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="ballots")
    code = models.CharField(max_length=100)
    number = models.PositiveIntegerField(null=True, blank=True)
    sitting = models.ForeignKey(
        Sitting, null=True, blank=True, on_delete=models.PROTECT, related_name="ballots"
    )
    text = models.ForeignKey(
        Text, null=True, blank=True, on_delete=models.PROTECT, related_name="ballots"
    )
    title = models.TextField()
    kind = models.CharField(max_length=200, blank=True, db_comment="In the words of the source.")
    outcome = models.CharField(max_length=16, choices=Outcome)
    detail = models.CharField(
        max_length=16,
        choices=Detail,
        default=Detail.NONE,
        db_comment="Which votes are listed: a member who is not may have voted.",
    )
    votes_for = models.PositiveIntegerField(null=True, blank=True)
    votes_against = models.PositiveIntegerField(null=True, blank=True)
    abstentions = models.PositiveIntegerField(null=True, blank=True)
    required = models.PositiveIntegerField(
        null=True, blank=True, db_comment="Votes needed to adopt, as published."
    )
    url = models.URLField(max_length=500, blank=True)

    class Meta(VersionedRecord.Meta):
        indexes = [
            *VersionedRecord.Meta.indexes,
            models.Index(fields=["legislature", "valid_from_earliest"]),
        ]
        constraints = [
            *VersionedRecord.Meta.constraints,
            NoCertainOverlap(
                fields=["legislature", "code"],
                name="%(app_label)s_%(class)s_one_version",
                violation_error_message="This ballot is already recorded.",
            ),
        ]

    def __str__(self):
        return f"{self.number or self.code}. {self.title[:150]}"


class GroupResult(AuditedModel):
    """How a group voted, as the source counts it."""

    ballot = models.ForeignKey(Ballot, on_delete=models.CASCADE, related_name="group_results")
    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="results")
    position = models.CharField(
        max_length=16, choices=Position, blank=True, db_comment="Of its majority, if published."
    )
    members = models.PositiveIntegerField(null=True, blank=True)
    votes_for = models.PositiveIntegerField(null=True, blank=True)
    votes_against = models.PositiveIntegerField(null=True, blank=True)
    abstentions = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["ballot", "group"]
        constraints = [models.UniqueConstraint(fields=["ballot", "group"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.group}: {self.get_position_display()}"


class Vote(AuditedModel):
    """What one person voted. An absence of row is not an abstention: see ``Ballot.detail``."""

    ballot = models.ForeignKey(Ballot, on_delete=models.CASCADE, related_name="votes")
    participant = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="votes")
    group = models.ForeignKey(
        Group,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="votes",
        db_comment="Group that day.",
    )
    position = models.CharField(max_length=16, choices=Position)
    by_proxy = models.BooleanField(default=False)
    intended = models.CharField(
        max_length=16,
        choices=Position,
        blank=True,
        db_comment="What the person later said they meant to vote. The result does not change.",
    )
    reason = models.CharField(
        max_length=200, blank=True, db_comment="Why they did not vote, as published."
    )

    class Meta:
        ordering = ["ballot", "participant"]
        constraints = [models.UniqueConstraint(fields=["ballot", "participant"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.participant}: {self.get_position_display()}"


class Declaration(AuditedModel):
    """What a person declared of their interests on a day. A later one replaces it entirely.

    It states facts. Whether an interest weighed on a vote is for the reader to judge.
    """

    participant = models.ForeignKey(
        Participant, on_delete=models.PROTECT, related_name="declarations"
    )
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=200)
    role = models.CharField(
        max_length=300, blank=True, db_comment="Office for which it was made, as published."
    )
    filed_on = models.DateField()
    published_on = models.DateField(null=True, blank=True)
    url = models.URLField(max_length=500, blank=True)

    class Meta:
        ordering = ["-filed_on", "-pk"]
        indexes = [models.Index(fields=["participant", "filed_on"])]
        constraints = [models.UniqueConstraint(fields=["source", "code"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.participant} ({self.filed_on})"


class Interest(AuditedModel):
    """One line of a declaration."""

    class Kind(models.TextChoices):
        EMPLOYMENT = "employment"
        CONSULTING = "consulting"
        LEADERSHIP = "leadership", "seat in a governing body"
        SHAREHOLDING = "shareholding"
        VOLUNTEERING = "volunteering"
        OFFICE = "office", "elected office"

    declaration = models.ForeignKey(Declaration, on_delete=models.CASCADE, related_name="interests")
    position = models.PositiveIntegerField()
    kind = models.CharField(max_length=16, choices=Kind)
    organization = models.TextField(blank=True, db_comment="As declared, not matched to a company.")
    activity = models.TextField(blank=True)
    starts = models.CharField(
        max_length=10, blank=True, db_comment="ISO 8601, as precise as declared, such as 2022-05."
    )
    ends = models.CharField(
        max_length=10,
        blank=True,
        db_comment="Same format. Empty if it was going on, or if the source does not say.",
    )

    class Meta:
        ordering = ["declaration", "position"]
        constraints = [models.UniqueConstraint(fields=["declaration", "position"], name=_UNIQUE)]

    def __str__(self):
        return self.organization[:200] or self.activity[:200]
