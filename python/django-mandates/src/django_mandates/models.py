import uuid
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _
from django_temporal_core import NoCertainOverlap
from django_temporal_core.audit import AuditedModel
from django_temporal_core.models import Source, VersionedRecord


class PersonQuerySet(models.QuerySet):
    def with_code(self, scheme, code):
        """The person who has an external identifier, whichever source gave it."""
        root = (
            PersonCode.objects.filter(scheme__key=scheme, code=code)
            .annotate(root=Coalesce("person__same_as_id", "person_id"))
            .values("root")
        )
        return self.filter(pk__in=root)


class Person(AuditedModel):
    """Someone known for a public office.

    Only what the office makes public belongs here. There is deliberately no field for a birth
    date, an address, a profession or a sex: do not add them.
    """

    id = models.UUIDField(_("id"), primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(
        _("name"), max_length=300, db_comment="Usual full name, given name first."
    )
    given_name = models.CharField(_("given name"), max_length=150, blank=True)
    family_name = models.CharField(
        _("family name"), max_length=150, blank=True, db_comment="Empty if not told."
    )
    same_as = models.ForeignKey(
        "self",
        verbose_name=_("same as"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="duplicates",
        db_comment="The row to use instead, when two sources turned out to name one person.",
    )

    # Any: the type checker does not see the methods that the manager takes from the queryset.
    objects: Any = PersonQuerySet.as_manager()

    class Meta:
        verbose_name = _("person")
        verbose_name_plural = _("people")
        ordering = ["family_name", "name"]
        indexes = [models.Index(fields=["name"], name="mandates_person_name")]
        constraints = [
            models.CheckConstraint(
                condition=Q(same_as__isnull=True) | ~Q(same_as=F("id")),
                name="%(app_label)s_%(class)s_not_itself",
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.same_as_id is None:
            return
        # One step at most, so that a reader never has to follow a chain.
        if self.same_as_id == self.pk or self.same_as.same_as_id is not None:
            raise ValidationError(
                {"same_as": _("Choose the row that the others already point to.")}
            )
        if self.duplicates.exists():
            raise ValidationError({"same_as": _("Other rows point to this one: move them first.")})

    def merge_into(self, other):
        """Declare that ``other`` is the same person. Nothing is lost: clear ``same_as`` to undo."""
        other = type(self).objects.select_related("same_as").get(pk=other.pk)  # It may have moved.
        root = other.same_as or other
        if root.pk == self.pk:
            return
        self.duplicates.update(same_as=root)
        self.same_as = root
        self.save()

    merge_into.alters_data = True  # type: ignore[attr-defined]


class Reference(AuditedModel):
    """A vocabulary entry chosen by the project using this library, which provides none."""

    key = models.SlugField(
        _("key"),
        max_length=100,
        unique=True,
        db_comment="Stable key used by queries and other languages.",
    )
    name = models.CharField(_("name"), max_length=200)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class IdentifierScheme(Reference):
    """A system of identifiers of people, such as Wikidata."""

    class Meta:
        verbose_name = _("identifier scheme")
        verbose_name_plural = _("identifier schemes")
        ordering = ["key"]


class PersonCode(AuditedModel):
    """An identifier of a person in another system. A person can have several."""

    person = models.ForeignKey(
        Person, verbose_name=_("person"), on_delete=models.CASCADE, related_name="codes"
    )
    scheme = models.ForeignKey(
        IdentifierScheme, verbose_name=_("scheme"), on_delete=models.PROTECT, related_name="codes"
    )
    code = models.CharField(_("code"), max_length=200)

    class Meta:
        verbose_name = _("person code")
        verbose_name_plural = _("person codes")
        ordering = ["scheme", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["scheme", "code"], name="%(app_label)s_%(class)s_unique"
            )
        ]

    def __str__(self):
        return self.code


class Role(Reference):
    """A kind of office, such as mayor, minister or member of parliament."""

    position = models.PositiveSmallIntegerField(
        _("position"),
        default=100,
        db_comment="Order in which offices are shown, the smallest first.",
    )

    class Meta:
        verbose_name = _("role")
        verbose_name_plural = _("roles")
        ordering = ["position", "key"]


class Office(AuditedModel):
    """A seat that people hold in turn, or together: the mayor of a town, a government.

    ``subject_kind`` and ``subject_key`` say what is governed: a territory, an institution, a
    company. This package never resolves them, so it depends on no other application.
    """

    role = models.ForeignKey(
        Role, verbose_name=_("role"), on_delete=models.PROTECT, related_name="offices"
    )
    subject_kind = models.CharField(
        _("subject kind"),
        max_length=100,
        db_comment="Type of thing, such as territory or institution.",
    )
    subject_key = models.CharField(
        _("subject key"),
        max_length=200,
        db_comment="Stable identifier in the application that owns the subject.",
    )
    code = models.CharField(
        _("code"),
        max_length=100,
        blank=True,
        db_comment="Tells apart the offices of one role for one subject; usually empty.",
    )
    name = models.CharField(
        _("name"), max_length=300, blank=True, db_comment="Display help for the back office."
    )
    is_shared = models.BooleanField(
        _("is shared"),
        default=False,
        db_comment="Whether several people normally hold it together, such as a government.",
    )

    class Meta:
        verbose_name = _("office")
        verbose_name_plural = _("offices")
        ordering = ["role", "name", "id"]
        indexes = [
            models.Index(fields=["subject_kind", "subject_key"], name="mandates_office_subject")
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["role", "subject_kind", "subject_key", "code"],
                name="%(app_label)s_%(class)s_unique",
            )
        ]

    def __str__(self):
        return self.name or f"{self.role} ({self.subject_kind} {self.subject_key})"


class Term(VersionedRecord):
    """One person holding one office for a time, according to one source.

    ``valid`` is the time in office. Sources that disagree coexist: each has its own terms, and
    the reader decides which to trust first. A person can hold several offices at once.
    """

    person = models.ForeignKey(
        Person, verbose_name=_("person"), on_delete=models.PROTECT, related_name="terms"
    )
    office = models.ForeignKey(
        Office, verbose_name=_("office"), on_delete=models.PROTECT, related_name="terms"
    )
    source = models.ForeignKey(
        Source, verbose_name=_("source"), on_delete=models.PROTECT, related_name="terms"
    )
    title = models.CharField(
        _("title"),
        max_length=500,
        blank=True,
        db_comment="Title or portfolio in the words of the source; empty if it adds nothing.",
    )
    constituency = models.CharField(
        _("constituency"),
        max_length=300,
        blank=True,
        db_comment="Where the person was elected, if it matters.",
    )
    end_reason = models.CharField(
        _("end reason"),
        max_length=300,
        blank=True,
        db_comment="Why the term ended, in the words of the source.",
    )
    evidence = models.URLField(
        _("evidence"),
        max_length=500,
        blank=True,
        db_comment="A page that shows this very term, if there is one.",
    )

    class Meta(VersionedRecord.Meta):
        verbose_name = _("term")
        verbose_name_plural = _("terms")
        constraints = [
            *VersionedRecord.Meta.constraints,
            NoCertainOverlap(
                fields=["office", "person", "source", "title", "constituency"],
                name="%(app_label)s_%(class)s_no_duplicate",
                violation_error_message="This source already says so for a part of this time.",
            ),
        ]

    def __str__(self):
        return f"{self.person}, {self.title or self.office}"
