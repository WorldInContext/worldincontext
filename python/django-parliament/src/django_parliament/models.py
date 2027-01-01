from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _
from django_temporal_core import NoCertainOverlap
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord

_UNIQUE = "%(app_label)s_%(class)s_unique"


def _ends_after_start(start, end, name):
    return models.CheckConstraint(
        condition=Q(**{f"{end}__isnull": True})
        | Q(**{f"{start}__isnull": True})
        | Q(**{f"{end}__gte": F(start)}),
        name=f"%(app_label)s_%(class)s_{name}",
    )


class Chamber(AuditedModel):
    """An assembly that sits and votes: a house of parliament, a congress, a council."""

    class Layout(models.TextChoices):
        """How the seats of its room are set out."""

        SEMICIRCLE = "semicircle", _("Semicircle")
        BENCHES = "benches", _("two sides that face each other")
        HORSESHOE = "horseshoe", _("Horseshoe")
        CIRCLE = "circle", _("Circle")
        ROWS = "rows", _("rows that face the chair")

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=200)
    place_kind = models.CharField(
        _("place kind"),
        max_length=100,
        blank=True,
        db_comment="Type of the place it represents, as territory.",
    )
    place_key = models.CharField(
        _("place key"),
        max_length=200,
        blank=True,
        db_comment="Stable identifier in the application that owns the place.",
    )
    timezone = models.CharField(
        _("timezone"),
        max_length=64,
        default="UTC",
        db_comment="IANA name, to show the times of its sittings.",
    )
    layout = models.CharField(
        _("layout"),
        max_length=16,
        choices=Layout,
        blank=True,
        db_comment="How the seats of its room are set out. Empty if it is not known.",
    )
    url = models.URLField(_("url"), max_length=500, blank=True)

    class Meta:
        verbose_name = _("chamber")
        verbose_name_plural = _("chambers")
        ordering = ["code"]
        indexes = [models.Index(fields=["place_kind", "place_key"])]

    def __str__(self):
        return self.name


class Legislature(AuditedModel):
    """The period between two general renewals of a chamber."""

    chamber = models.ForeignKey(
        Chamber, verbose_name=_("chamber"), on_delete=models.PROTECT, related_name="legislatures"
    )
    code = models.CharField(_("code"), max_length=100)
    name = models.CharField(_("name"), max_length=200)
    starts_on = models.DateField(_("starts on"), null=True, blank=True)
    ends_on = models.DateField(
        _("ends on"), null=True, blank=True, db_comment="Last day; NULL if current."
    )

    class Meta:
        verbose_name = _("legislature")
        verbose_name_plural = _("legislatures")
        ordering = ["chamber", "-starts_on", "code"]
        constraints = [
            models.UniqueConstraint(fields=["chamber", "code"], name=_UNIQUE),
            _ends_after_start("starts_on", "ends_on", "dates"),
        ]

    def __str__(self):
        return self.name


class Group(AuditedModel):
    """Members of a legislature who sit together. A group that changes its name is another one."""

    legislature = models.ForeignKey(
        Legislature, verbose_name=_("legislature"), on_delete=models.PROTECT, related_name="groups"
    )
    code = models.CharField(_("code"), max_length=100)
    name = models.CharField(_("name"), max_length=300)
    short_name = models.CharField(_("short name"), max_length=50, blank=True)
    color = models.CharField(
        _("color"),
        max_length=7,
        blank=True,
        db_comment="#rrggbb published by the source, or empty.",
    )
    place = models.PositiveSmallIntegerField(
        _("place"),
        null=True,
        blank=True,
        db_comment="Where its members sit, from left to right: 1 is the leftmost group. "
        "NULL if it is not known, or if they do not sit together.",
    )
    starts_on = models.DateField(_("starts on"), null=True, blank=True)
    ends_on = models.DateField(
        _("ends on"), null=True, blank=True, db_comment="Last day; NULL if current."
    )

    class Meta:
        verbose_name = _("group")
        verbose_name_plural = _("groups")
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

    scheme = models.CharField(_("scheme"), max_length=100, db_comment="Who gives the code.")
    code = models.CharField(_("code"), max_length=200)
    name = models.CharField(
        _("name"),
        max_length=200,
        db_comment="Name given by the source, to be shown with the votes.",
    )

    class Meta:
        verbose_name = _("participant")
        verbose_name_plural = _("participants")
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["scheme", "code"], name=_UNIQUE)]

    def __str__(self):
        return self.name


class Text(AuditedModel):
    """What a chamber examines: a bill, a resolution, a budget. It may become a law."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        ENACTED = "enacted", _("became a law")
        #: Such as a resolution, that never becomes a law.
        ADOPTED = "adopted", _("Adopted")
        REJECTED = "rejected", _("Rejected")
        WITHDRAWN = "withdrawn", _("Withdrawn")
        LAPSED = "lapsed", _("Lapsed")

    chamber = models.ForeignKey(
        Chamber, verbose_name=_("chamber"), on_delete=models.PROTECT, related_name="texts"
    )
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="+"
    )
    code = models.CharField(_("code"), max_length=100)
    title = models.TextField(_("title"))
    kind = models.CharField(
        _("kind"), max_length=200, blank=True, db_comment="In the words of the source."
    )
    opened_on = models.DateField(_("opened on"), null=True, blank=True)
    url = models.URLField(_("url"), max_length=500, blank=True)
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=Status,
        blank=True,
        db_comment="Empty if the source does not say.",
    )
    law_number = models.CharField(
        _("law number"),
        max_length=100,
        blank=True,
        db_comment="Official number of the law that it became.",
    )
    summary = models.TextField(
        _("summary"), blank=True, db_comment="What it does, in the words of the source. Plain text."
    )
    document_url = models.URLField(
        _("document url"),
        max_length=500,
        blank=True,
        db_comment="The whole text, in its last known version.",
    )
    same_as = models.ForeignKey(
        "self",
        verbose_name=_("same as"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="others",
        db_comment="The same text, followed by another chamber: that one is the one to show.",
    )

    class Meta:
        verbose_name = _("text")
        verbose_name_plural = _("texts")
        ordering = ["-opened_on", "-pk"]
        constraints = [models.UniqueConstraint(fields=["chamber", "code"], name=_UNIQUE)]

    def __str__(self):
        return self.title[:200]


class TextStep(AuditedModel):
    """One moment of the life of a text, in any chamber or outside of them."""

    class Kind(models.TextChoices):
        INTRODUCED = "introduced", _("introduced or sent to a chamber")
        COMMITTEE = "committee", _("Committee")
        ADOPTED = "adopted", _("Adopted")
        REJECTED = "rejected", _("Rejected")
        WITHDRAWN = "withdrawn", _("Withdrawn")
        #: By a court, or by whoever checks that it follows the constitution.
        REVIEW = "review", _("Review")
        VETOED = "vetoed", _("Vetoed")
        ENACTED = "enacted", _("signed: it is a law")
        PUBLISHED = "published", _("Published")
        #: A law has several when its parts do not all apply from the same day.
        IN_FORCE = "in_force", _("applies from this day")
        OTHER = "other", _("Other")

    text = models.ForeignKey(
        Text, verbose_name=_("text"), on_delete=models.CASCADE, related_name="steps"
    )
    #: It can be another one than the source of the text, such as an official journal.
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="+"
    )
    position = models.PositiveIntegerField(_("position"))
    happened_on = models.DateField(_("happened on"))
    kind = models.CharField(_("kind"), max_length=16, choices=Kind, default=Kind.OTHER)
    title = models.CharField(_("title"), max_length=500)
    body = models.CharField(
        _("body"), max_length=200, blank=True, db_comment="Who did it, such as a chamber."
    )
    stage = models.CharField(
        _("stage"), max_length=200, blank=True, db_comment="Such as the second reading."
    )
    detail = models.TextField(_("detail"), blank=True, db_comment="In the words of the source.")
    url = models.URLField(_("url"), max_length=500, blank=True)

    class Meta:
        verbose_name = _("text step")
        verbose_name_plural = _("text steps")
        ordering = ["text", "position"]
        indexes = [models.Index(fields=["kind", "happened_on"])]
        constraints = [models.UniqueConstraint(fields=["text", "position"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.happened_on} {self.title}"


class Sitting(AuditedModel):
    """A meeting of a chamber or of one of its committees, planned or held."""

    class Kind(models.TextChoices):
        PLENARY = "plenary", _("Plenary")
        COMMITTEE = "committee", _("Committee")
        OTHER = "other", _("Other")

    class Status(models.TextChoices):
        PLANNED = "planned", _("Planned")
        CONFIRMED = "confirmed", _("Confirmed")
        CANCELLED = "cancelled", _("Cancelled")

    chamber = models.ForeignKey(
        Chamber, verbose_name=_("chamber"), on_delete=models.PROTECT, related_name="sittings"
    )
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="+"
    )
    code = models.CharField(_("code"), max_length=100)
    kind = models.CharField(_("kind"), max_length=16, choices=Kind, default=Kind.PLENARY)
    title = models.TextField(_("title"), blank=True)
    starts_at = models.DateTimeField(_("starts at"))
    time_known = models.BooleanField(
        _("time known"),
        default=True,
        db_comment="False: the source only gives the day, and starts_at is noon there.",
    )
    ends_at = models.DateTimeField(_("ends at"), null=True, blank=True)
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=Status,
        default=Status.PLANNED,
        db_comment="What the agenda says. It does not say that the sitting is under way.",
    )
    room = models.CharField(_("room"), max_length=300, blank=True)
    url = models.URLField(_("url"), max_length=500, blank=True)

    class Meta:
        verbose_name = _("sitting")
        verbose_name_plural = _("sittings")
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

    sitting = models.ForeignKey(
        Sitting, verbose_name=_("sitting"), on_delete=models.CASCADE, related_name="agenda"
    )
    position = models.PositiveIntegerField(_("position"))
    title = models.TextField(_("title"))
    text = models.ForeignKey(
        Text,
        verbose_name=_("text"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agenda_items",
    )

    class Meta:
        verbose_name = _("agenda item")
        verbose_name_plural = _("agenda items")
        ordering = ["sitting", "position"]
        constraints = [models.UniqueConstraint(fields=["sitting", "position"], name=_UNIQUE)]

    def __str__(self):
        return self.title[:200]


class Speech(AuditedModel):
    """One passage of the official report of a sitting, in its order."""

    sitting = models.ForeignKey(
        Sitting, verbose_name=_("sitting"), on_delete=models.CASCADE, related_name="speeches"
    )
    position = models.PositiveIntegerField(_("position"))
    participant = models.ForeignKey(
        Participant,
        verbose_name=_("participant"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="speeches",
        db_comment="NULL for a title, or for someone that the report does not identify.",
    )
    speaker = models.CharField(
        _("speaker"), max_length=300, blank=True, db_comment="As the report names them."
    )
    heading = models.TextField(_("heading"), blank=True, db_comment="What was being discussed.")
    content = models.TextField(_("content"))

    class Meta:
        verbose_name = _("speech")
        verbose_name_plural = _("speeches")
        ordering = ["sitting", "position"]
        constraints = [models.UniqueConstraint(fields=["sitting", "position"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.speaker}: {self.content[:80]}"


class Position(models.TextChoices):
    FOR = "for", _("For")
    AGAINST = "against", _("Against")
    ABSTENTION = "abstention", _("Abstention")
    #: Counted by the source as not taking part, for a stated reason or not.
    NOT_VOTING = "not_voting", _("Not Voting")


class Ballot(VersionedRecord):
    """A vote of a chamber and its result. ``valid`` is the day it was held.

    A ballot that the source corrects is a new version, with its own votes: what was published
    before stays readable.
    """

    class Outcome(models.TextChoices):
        ADOPTED = "adopted", _("Adopted")
        REJECTED = "rejected", _("Rejected")
        UNKNOWN = "unknown", _("Unknown")

    class Detail(models.TextChoices):
        #: Every member who took part is listed.
        FULL = "full", _("Full")
        #: Only those who did not follow their group are listed.
        DISSENTERS = "dissenters", _("Dissenters")
        NONE = "none", _("None")

    legislature = models.ForeignKey(
        Legislature, verbose_name=_("legislature"), on_delete=models.PROTECT, related_name="ballots"
    )
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="ballots"
    )
    code = models.CharField(_("code"), max_length=100)
    number = models.PositiveIntegerField(_("number"), null=True, blank=True)
    sitting = models.ForeignKey(
        Sitting,
        verbose_name=_("sitting"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="ballots",
    )
    text = models.ForeignKey(
        Text,
        verbose_name=_("text"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="ballots",
    )
    title = models.TextField(_("title"))
    kind = models.CharField(
        _("kind"), max_length=200, blank=True, db_comment="In the words of the source."
    )
    outcome = models.CharField(_("outcome"), max_length=16, choices=Outcome)
    detail = models.CharField(
        _("detail"),
        max_length=16,
        choices=Detail,
        default=Detail.NONE,
        db_comment="Which votes are listed: a member who is not may have voted.",
    )
    votes_for = models.PositiveIntegerField(_("votes for"), null=True, blank=True)
    votes_against = models.PositiveIntegerField(_("votes against"), null=True, blank=True)
    abstentions = models.PositiveIntegerField(_("abstentions"), null=True, blank=True)
    required = models.PositiveIntegerField(
        _("required"), null=True, blank=True, db_comment="Votes needed to adopt, as published."
    )
    url = models.URLField(_("url"), max_length=500, blank=True)

    class Meta(VersionedRecord.Meta):
        verbose_name = _("ballot")
        verbose_name_plural = _("ballots")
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

    ballot = models.ForeignKey(
        Ballot, verbose_name=_("ballot"), on_delete=models.CASCADE, related_name="group_results"
    )
    group = models.ForeignKey(
        Group, verbose_name=_("group"), on_delete=models.PROTECT, related_name="results"
    )
    position = models.CharField(
        _("position"),
        max_length=16,
        choices=Position,
        blank=True,
        db_comment="Of its majority, if published.",
    )
    members = models.PositiveIntegerField(_("members"), null=True, blank=True)
    votes_for = models.PositiveIntegerField(_("votes for"), null=True, blank=True)
    votes_against = models.PositiveIntegerField(_("votes against"), null=True, blank=True)
    abstentions = models.PositiveIntegerField(_("abstentions"), null=True, blank=True)

    class Meta:
        verbose_name = _("group result")
        verbose_name_plural = _("group results")
        ordering = ["ballot", "group"]
        constraints = [models.UniqueConstraint(fields=["ballot", "group"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.group}: {self.get_position_display()}"


class Vote(AuditedModel):
    """What one person voted. An absence of row is not an abstention: see ``Ballot.detail``."""

    ballot = models.ForeignKey(
        Ballot, verbose_name=_("ballot"), on_delete=models.CASCADE, related_name="votes"
    )
    participant = models.ForeignKey(
        Participant, verbose_name=_("participant"), on_delete=models.PROTECT, related_name="votes"
    )
    group = models.ForeignKey(
        Group,
        verbose_name=_("group"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="votes",
        db_comment="Group that day.",
    )
    position = models.CharField(_("position"), max_length=16, choices=Position)
    by_proxy = models.BooleanField(_("by proxy"), default=False)
    intended = models.CharField(
        _("intended"),
        max_length=16,
        choices=Position,
        blank=True,
        db_comment="What the person later said they meant to vote. The result does not change.",
    )
    reason = models.CharField(
        _("reason"), max_length=200, blank=True, db_comment="Why they did not vote, as published."
    )

    class Meta:
        verbose_name = _("vote")
        verbose_name_plural = _("votes")
        ordering = ["ballot", "participant"]
        constraints = [models.UniqueConstraint(fields=["ballot", "participant"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.participant}: {self.get_position_display()}"


class Declaration(AuditedModel):
    """What a person declared of their interests on a day. A later one replaces it entirely.

    It states facts. Whether an interest weighed on a vote is for the reader to judge.
    """

    participant = models.ForeignKey(
        Participant,
        verbose_name=_("participant"),
        on_delete=models.PROTECT,
        related_name="declarations",
    )
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="+"
    )
    code = models.CharField(_("code"), max_length=200)
    role = models.CharField(
        _("role"),
        max_length=300,
        blank=True,
        db_comment="Office for which it was made, as published.",
    )
    filed_on = models.DateField(_("filed on"))
    published_on = models.DateField(_("published on"), null=True, blank=True)
    url = models.URLField(_("url"), max_length=500, blank=True)

    class Meta:
        verbose_name = _("declaration")
        verbose_name_plural = _("declarations")
        ordering = ["-filed_on", "-pk"]
        indexes = [models.Index(fields=["participant", "filed_on"])]
        constraints = [models.UniqueConstraint(fields=["source", "code"], name=_UNIQUE)]

    def __str__(self):
        return f"{self.participant} ({self.filed_on})"


class Interest(AuditedModel):
    """One line of a declaration."""

    class Kind(models.TextChoices):
        EMPLOYMENT = "employment", _("Employment")
        CONSULTING = "consulting", _("Consulting")
        LEADERSHIP = "leadership", _("seat in a governing body")
        SHAREHOLDING = "shareholding", _("Shareholding")
        VOLUNTEERING = "volunteering", _("Volunteering")
        OFFICE = "office", _("elected office")

    declaration = models.ForeignKey(
        Declaration,
        verbose_name=_("declaration"),
        on_delete=models.CASCADE,
        related_name="interests",
    )
    position = models.PositiveIntegerField(_("position"))
    kind = models.CharField(_("kind"), max_length=16, choices=Kind)
    organization = models.TextField(
        _("organization"), blank=True, db_comment="As declared, not matched to a company."
    )
    activity = models.TextField(_("activity"), blank=True)
    starts = models.CharField(
        _("starts"),
        max_length=10,
        blank=True,
        db_comment="ISO 8601, as precise as declared, such as 2022-05.",
    )
    ends = models.CharField(
        _("ends"),
        max_length=10,
        blank=True,
        db_comment="Same format. Empty if it was going on, or if the source does not say.",
    )

    class Meta:
        verbose_name = _("interest")
        verbose_name_plural = _("interests")
        ordering = ["declaration", "position"]
        constraints = [models.UniqueConstraint(fields=["declaration", "position"], name=_UNIQUE)]

    def __str__(self):
        return self.organization[:200] or self.activity[:200]
