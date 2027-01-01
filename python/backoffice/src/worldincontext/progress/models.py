from django.db import models
from django.utils.translation import gettext_lazy as _
from django_temporal_core.audit import AuditedModel

from worldincontext.themes import LINES, OTHER_LINE


class Topic(AuditedModel):
    """A subject that readers can learn about a country, such as its laws or its population.

    The collectors keep the topics they find up to date, and only decide the other fields when
    they add one. An administrator can add a topic that nothing covers yet: it shows what is to
    come.
    """

    code = models.CharField(_("code"), max_length=150, unique=True)
    name = models.CharField(_("name"), max_length=200)
    sector = models.CharField(
        _("sector"), max_length=100, help_text=_("Title of a group of topics, such as: Health.")
    )
    line = models.CharField(
        _("line"),
        max_length=20,
        choices=[(line.code, line.name) for line in LINES],
        default=OTHER_LINE,
        help_text=_("Where readers find it in the application."),
    )
    position = models.PositiveIntegerField(
        _("order"), default=9000, help_text=_("The sectors follow the order of their first topic.")
    )
    is_computed = models.BooleanField(
        _("is computed"),
        default=False,
        editable=False,
        db_comment="False for a topic that an administrator announced and that nothing covers.",
    )
    is_published = models.BooleanField(_("published"), default=True)
    is_expected = models.BooleanField(
        _("expected everywhere"),
        default=True,
        help_text=_(
            "Untick it if many countries never have it, such as volcanoes: it is then left "
            "out of the progress of the others."
        ),
    )
    recent_days = models.PositiveIntegerField(
        _("recent for (days)"),
        null=True,
        blank=True,
        help_text=_(
            "Data that ends earlier than this is shown as old. Empty if it never gets old."
        ),
    )

    class Meta:
        verbose_name = _("topic")
        verbose_name_plural = _("topics")
        ordering = ["position", "code"]

    def __str__(self):
        return self.name


class TopicSource(AuditedModel):
    """Where the entries come from. The pipeline of the same code says when it was last read."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=300)
    publisher = models.CharField(max_length=200, blank=True)
    url = models.URLField(max_length=500, blank=True)
    license = models.CharField(max_length=200, blank=True)
    refresh_days = models.PositiveSmallIntegerField(
        null=True, db_comment="How often it is read again; NULL for a fixed edition."
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class Level(models.TextChoices):
    """How far into a country the data goes."""

    COUNTRY = "country"
    DIVISION = "division"
    CITY = "city"


class Entry(AuditedModel):
    """What one source has on one topic, for one country and level. Computed, never typed in."""

    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name="entries")
    source = models.ForeignKey(TopicSource, on_delete=models.CASCADE, related_name="entries")
    territory_key = models.CharField(
        max_length=36, db_comment="UUID of a territory on the map of the countries of today."
    )
    level = models.CharField(max_length=16, choices=Level)
    first_day = models.DateField(null=True, db_comment="NULL if there is no limit.")
    last_day = models.DateField(
        null=True, db_comment="Last day with data; NULL if it is still true or has no date."
    )
    items = models.PositiveIntegerField(
        null=True,
        db_comment="Number of events, laws and so on, or of places under the country. NULL for "
        "the figures of the country itself.",
    )

    class Meta:
        verbose_name_plural = "entries"
        ordering = ["topic", "territory_key", "level", "source"]
        indexes = [models.Index(fields=["territory_key"])]
        constraints = [
            models.UniqueConstraint(
                fields=["topic", "source", "territory_key", "level"], name="progress_entry_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(level__in=Level.values), name="progress_entry_level"
            ),
        ]

    def __str__(self):
        return f"{self.topic} / {self.territory_key}"
