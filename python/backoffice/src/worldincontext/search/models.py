from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import F, Func, TextField, Value
from django.utils.translation import gettext_lazy as _


class Entry(models.Model):
    """Something that readers can find by its name, then open. Computed, never typed in."""

    kind = models.CharField(
        _("kind"), max_length=30, db_comment="Such as city or law: see collect.py."
    )
    key = models.CharField(
        _("key"),
        max_length=350,
        db_comment="What the API opens. After a #, what tells apart the former names of one thing.",
    )
    nature = models.CharField(
        _("nature"), max_length=100, blank=True, db_comment="A code that says more than the kind."
    )
    name = models.CharField(_("name"), max_length=500, db_comment="In French if it is known.")
    detail = models.CharField(
        _("detail"),
        max_length=500,
        blank=True,
        db_comment="What tells it apart from the same name elsewhere.",
    )
    translations = models.JSONField(
        _("translations"),
        default=dict,
        db_comment="By language, [name, detail] where they are not those above.",
    )
    spellings = models.TextField(
        _("spellings"), db_comment="Every name, as searchable() writes it, each one between two |."
    )
    weight = models.PositiveSmallIntegerField(
        _("weight"),
        db_comment="From 0 to 999: of two names that match as well, the heaviest comes first.",
    )
    first_day = models.DateField(_("first day"), null=True, db_comment="NULL if there is no limit.")
    last_day = models.DateField(
        _("last day"), null=True, db_comment="Included. NULL if there is no limit."
    )

    class Meta:
        verbose_name = _("entry")
        verbose_name_plural = _("entries")
        constraints = [
            models.UniqueConstraint(fields=["kind", "key"], name="search_entry_unique"),
            models.CheckConstraint(condition=models.Q(weight__lt=1000), name="search_entry_weight"),
        ]
        indexes = [
            # By the start of each word. search.sql must write the same expression.
            GinIndex(
                Func(
                    Func(
                        Func(F("spellings"), Value("|"), function="btrim"),
                        Value("[| ]+"),
                        function="regexp_split_to_array",
                    ),
                    function="array_to_tsvector",
                    output_field=TextField(),
                ),
                name="search_entry_words",
            ),
        ]

    def __str__(self):
        return self.name
