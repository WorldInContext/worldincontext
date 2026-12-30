from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django_temporal_core import OnePerPeriod
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import VersionedRecord

from .votes import problem

_UNIQUE = "%(app_label)s_%(class)s_unique"
_is_color = RegexValidator(r"^#[0-9a-fA-F]{6}\Z", "Write a colour like #2E9E5B.")


class Source(AuditedModel):
    """A published dataset, precise enough for a reader to find the results again."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=300)
    publisher = models.CharField(max_length=200)
    url = models.URLField(max_length=500, blank=True)
    license = models.CharField(max_length=200, blank=True)
    note = models.TextField(
        blank=True, db_comment="What a reader must know about this source, such as what it lacks."
    )
    is_published = models.BooleanField(
        default=True, db_comment="Readers must never see the elections of a source without it."
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class Affiliation(AuditedModel):
    """A party, or the political label that an administration gives to candidates.

    Its colour serves every election: an administrator changes it in one place.
    """

    scheme = models.CharField(max_length=50, db_comment="Who gives the code, such as fr-nuance.")
    code = models.CharField(max_length=50)
    name = models.CharField(max_length=300)
    color = models.CharField(
        "colour",
        max_length=7,
        blank=True,
        validators=[_is_color],
        help_text="Such as #2E9E5B. Empty if it has none.",
    )

    class Meta:
        ordering = ["scheme", "code"]
        constraints = [models.UniqueConstraint(fields=["scheme", "code"], name=_UNIQUE)]

    def __str__(self):
        return self.name


class Kind(models.TextChoices):
    PRESIDENT = "president"
    PARLIAMENT = "parliament"
    EUROPEAN = "european"
    REGIONAL = "regional"
    LOCAL = "local"
    MUNICIPAL = "municipal"
    REFERENDUM = "referendum"
    OTHER = "other"


class Election(AuditedModel):
    """One vote: a round of an election, or a referendum."""

    code = models.CharField(max_length=100, unique=True)
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="elections")
    kind = models.CharField(max_length=16, choices=Kind)
    name = models.CharField(max_length=300, db_comment="With its year, but without its round.")
    round = models.PositiveSmallIntegerField(
        null=True, blank=True, db_comment="From 1. NULL if there is only one."
    )
    question = models.TextField(blank=True, db_comment="Asked to the voters of a referendum.")
    held_on = models.DateField(db_comment="The main day, if some places vote on another one.")
    place_kind = models.CharField(
        max_length=100, blank=True, db_comment="Type of the place that votes, such as territory."
    )
    place_key = models.CharField(
        max_length=200,
        blank=True,
        db_comment="Stable identifier in the application that owns the place.",
    )
    note = models.TextField(blank=True, db_comment="What a reader must know about these results.")

    class Meta:
        ordering = ["-held_on", "code"]

    def __str__(self):
        return f"{self.name} ({self.round})" if self.round else self.name


class Choice(AuditedModel):
    """What one can vote for: a candidate, a list, a party, or an answer."""

    election = models.ForeignKey(Election, on_delete=models.CASCADE, related_name="choices")
    code = models.CharField(max_length=100)
    name = models.CharField(max_length=300)
    affiliation = models.ForeignKey(
        Affiliation,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="choices",
        db_comment="NULL if the source gives none, or for an answer.",
    )

    class Meta:
        ordering = ["election", "code"]
        constraints = [models.UniqueConstraint(fields=["election", "code"], name=_UNIQUE)]

    def __str__(self):
        return self.name


def _at_most(name, limit):
    """A check between two numbers. It passes if one is not known."""
    return models.CheckConstraint(
        condition=Q(**{f"{name}__isnull": True})
        | Q(**{f"{limit}__isnull": True})
        | Q(**{f"{name}__lte": F(limit)}),
        name=f"%(app_label)s_%(class)s_{name}",
    )


class Result(VersionedRecord):
    """One version of the result of an election in a place. ``valid`` is the day of the vote.

    Use ``correct()`` when the source revises it. A number that the source does not give is NULL:
    it is never computed nor replaced by 0.
    """

    election = models.ForeignKey(Election, on_delete=models.PROTECT, related_name="results")
    place_kind = models.CharField(max_length=100, db_comment="Type of the place, as territory.")
    place_key = models.CharField(
        max_length=200, db_comment="Stable identifier in the application that owns the place."
    )
    label = models.CharField(
        max_length=200, db_comment="Name of the place in the source. Not an authoritative name."
    )
    registered = models.PositiveIntegerField(null=True, blank=True)
    voters = models.PositiveIntegerField(null=True, blank=True)
    blank = models.PositiveIntegerField(
        null=True, blank=True, db_comment="Blank votes, only if the source counts them apart."
    )
    spoiled = models.PositiveIntegerField(
        null=True, blank=True, db_comment="Spoiled votes, only if the source counts them apart."
    )
    expressed = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_comment="Votes for one of the choices, as the source counts them. More than the voters "
        "where each one has several votes.",
    )
    votes = models.JSONField(
        default=list,
        blank=True,
        db_comment="List of {choice, votes}, the most voted for first. A missing choice could "
        "not be voted for there, or was not given: never show 0 for it.",
    )

    class Meta(VersionedRecord.Meta):
        indexes = [
            *VersionedRecord.Meta.indexes,
            models.Index(fields=["place_key", "election"]),
        ]
        constraints = [
            *VersionedRecord.Meta.constraints,
            _at_most("voters", "registered"),
            OnePerPeriod(
                fields=["election", "place_kind", "place_key"],
                name="%(app_label)s_%(class)s_one_per_place",
                violation_error_message="This place already has a result for this election.",
            ),
        ]

    def __str__(self):
        return f"{self.election}: {self.label}"

    def clean(self):
        super().clean()
        if self.election_id is None:
            return
        known = set(self.election.choices.values_list("code", flat=True))
        if reason := problem(self.votes, known):
            raise ValidationError({"votes": reason})
