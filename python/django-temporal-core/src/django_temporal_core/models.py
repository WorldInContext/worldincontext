import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

from django.core import checks
from django.core.exceptions import ValidationError
from django.db import connections, models, router, transaction
from django.db.models import Case, F, Q, Value, When
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from .audit import AUDIT_FIELDS, AuditedModel
from .constraints import NoCertainOverlap, VersionConstraint
from .exceptions import ImmutableHistoryError, StaleVersionError
from .values import PartialDate, Precision, TemporalRange

_UNDATED = [Precision.OPEN, Precision.UNKNOWN]


class KnowledgeClock(models.Model):
    """One row per versioned model: its write lock and the instant of its last revision.

    Writers of a model take turns until they commit, so each sees the versions recorded by the
    others before checking the rules between versions. It works on every database, unlike
    exclusion constraints.
    """

    model = models.CharField(max_length=200, primary_key=True)
    last_instant = models.DateTimeField(default=datetime(1970, 1, 1, tzinfo=UTC))

    def __str__(self):
        return self.model


class Source(AuditedModel):
    """A published dataset, precise enough for a reader to find its facts again.

    One table for every package that records what datasets say: ``code`` tells them apart, and
    the rows that refer to a source say what it is about.
    """

    code = models.CharField(_("code"), max_length=100, unique=True)
    name = models.CharField(_("name"), max_length=300)
    publisher = models.CharField(_("publisher"), max_length=200)
    url = models.URLField(_("url"), max_length=500, blank=True)
    license = models.CharField(_("license"), max_length=200, blank=True)
    note = models.TextField(
        _("note"),
        blank=True,
        db_comment="What a reader must know about this source, such as its scope.",
    )
    is_published = models.BooleanField(
        _("is published"),
        default=True,
        db_comment="Readers must never see what a source says without it.",
    )

    class Meta:
        verbose_name = _("source")
        verbose_name_plural = _("sources")
        ordering = ["code"]

    def __str__(self):
        return self.name


class Place(AuditedModel):
    """Where something is or happened: an address, a town, a region, a country, a battlefield.

    One table for every package that says where its facts are. A place is known by the code of a
    register, such as an official one, so that it can be matched with the territories of another
    application. The point only serves to draw a mark.
    """

    scheme = models.CharField(_("scheme"), max_length=100, db_comment="Register of the code.")
    code = models.CharField(_("code"), max_length=100)
    name = models.CharField(
        _("name"), max_length=300, blank=True, db_comment="Empty if not known yet."
    )
    level = models.CharField(
        _("level"),
        max_length=50,
        blank=True,
        db_comment="How precise it is, such as address, municipality or county; empty if the "
        "register does not say.",
    )
    latitude = models.DecimalField(
        _("latitude"),
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        db_comment="WGS 84. For a region or a country, somewhere in the middle: only draw a mark.",
    )
    longitude = models.DecimalField(
        _("longitude"), max_digits=9, decimal_places=6, null=True, blank=True, db_comment="WGS 84."
    )
    area_km2 = models.DecimalField(
        _("area km2"),
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        db_comment="Tells a town from a country; NULL if it is not known.",
    )
    citation = models.TextField(
        _("citation"), blank=True, db_comment="Source of the name and of the point."
    )

    class Meta:
        verbose_name = _("place")
        verbose_name_plural = _("places")
        ordering = ["scheme", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["scheme", "code"], name="%(app_label)s_%(class)s_unique"
            ),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True, longitude__isnull=True)
                | Q(
                    latitude__isnull=False,
                    longitude__isnull=False,
                    latitude__range=(-90, 90),
                    longitude__range=(-180, 180),
                ),
                name="%(app_label)s_%(class)s_point",
            ),
            models.CheckConstraint(
                condition=Q(area_km2__isnull=True) | Q(area_km2__gt=0),
                name="%(app_label)s_%(class)s_area",
            ),
        ]

    def __str__(self):
        return f"{self.name or '?'} ({self.code})"


class _Revision:
    """Remembers, until the transaction ends, the instant given to a model's revisions."""

    def __init__(self, key, instant):
        self.key = key
        self.instant = instant

    def __call__(self):
        """Nothing to do on commit: Django then forgets this object, which is the point."""


def _begin_revision(model, using):
    """Lock ``model`` against other writers and return the instant of this transaction.

    Later than any instant already given for the model, even if server clocks disagree.
    """
    connection = connections[using]
    key = model._meta.label_lower
    # Django drops these callbacks on commit, on rollback and on rollback to a savepoint.
    for __, callback, *__ in connection.run_on_commit:
        if isinstance(callback, _Revision) and callback.key == key:
            return callback.instant
    clocks = KnowledgeClock.objects.using(using).filter(pk=key)
    # Start with a write: it takes the lock, and SQLite cannot turn a read into one safely.
    if not clocks.update(last_instant=F("last_instant")):
        # First revision ever. If two writers race here, MySQL may report a deadlock to one.
        KnowledgeClock.objects.using(using).get_or_create(pk=key)
        clocks.update(last_instant=F("last_instant"))
    instant = max(timezone.now(), clocks.get().last_instant + timedelta(microseconds=1))
    clocks.update(last_instant=instant)
    transaction.on_commit(_Revision(key, instant), using=using)
    return instant


def _enforce_version_constraints(rows):
    for constraint in rows.model._meta.constraints:
        if isinstance(constraint, VersionConstraint):
            constraint.enforce(rows)


def _check_valid_at(value):
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError("valid_at must be a datetime.date.")


def _valid_on(day, start, end):
    return (Q(**{f"{start}__isnull": True}) | Q(**{f"{start}__lte": day})) & (
        Q(**{f"{end}__isnull": True}) | Q(**{f"{end}__gt": day})
    )


class VersionedQuerySet(models.QuerySet):
    def current(self):
        """Versions that are part of the best knowledge available now."""
        return self.filter(known_to__isnull=True)

    def as_of(self, valid_at, known_at=None):
        """Versions possibly valid on ``valid_at``, as the system knew them at ``known_at``.

        Without ``known_at``, uses the best knowledge available now. Uncertain bounds are
        included: use ``with_certainty`` to tell them apart.
        """
        _check_valid_at(valid_at)
        if known_at is None:
            known = self.current()
        else:
            if not isinstance(known_at, datetime) or timezone.is_naive(known_at):
                raise TypeError("known_at must be a timezone-aware datetime.")
            known = self.filter(
                Q(known_to__isnull=True) | Q(known_to__gt=known_at), known_from__lte=known_at
            )
        return known.filter(_valid_on(valid_at, "valid_from_earliest", "valid_to_latest"))

    def with_certainty(self, valid_at):
        """Annotate ``certainly_valid``: False when validity on that day is only possible."""
        _check_valid_at(valid_at)
        certain = (
            ~Q(valid_from_precision=Precision.UNKNOWN)
            & ~Q(valid_to_precision=Precision.UNKNOWN)
            & _valid_on(valid_at, "valid_from_latest", "valid_to_earliest")
        )
        return self.annotate(
            certainly_valid=Case(
                When(certain, then=Value(True)),
                default=Value(False),
                output_field=models.BooleanField(),
            )
        )

    def update(self, **kwargs):
        raise ImmutableHistoryError("Recorded versions cannot be updated: use correct().")

    update.alters_data = True  # type: ignore[attr-defined]

    def delete(self):
        raise ImmutableHistoryError("Recorded versions cannot be deleted: use retract().")

    delete.alters_data = True  # type: ignore[attr-defined]
    delete.queryset_only = True  # type: ignore[attr-defined]

    def bulk_create(
        self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, **kwargs
    ):
        """Record many versions at once, with the same checks as ``save()``.

        Objects that already carry ``known_from`` keep it, to restore a backup for instance.
        """
        if ignore_conflicts or update_conflicts:
            raise ImmutableHistoryError("bulk_create() cannot ignore or overwrite versions.")
        objs = list(objs)
        if not objs:
            return objs
        self._for_write = True
        dated = [obj for obj in objs if obj.known_from is None]
        pks = [obj.pk for obj in objs]
        try:
            with transaction.atomic(using=self.db):
                instant = _begin_revision(self.model, self.db)
                for obj in dated:
                    obj.known_from = instant
                if connections[self.db].features.can_return_rows_from_bulk_insert:
                    super().bulk_create(objs, batch_size=batch_size, **kwargs)
                else:  # MySQL does not tell which rows it inserted.
                    for obj in objs:
                        models.Model.save(obj, using=self.db, force_insert=True)
                written = [obj.pk for obj in objs]
                for start in range(0, len(written), 500):
                    _enforce_version_constraints(
                        self.model._base_manager.using(self.db).filter(
                            pk__in=written[start : start + 500]
                        )
                    )
        except BaseException:
            for obj in dated:
                obj.known_from = None
            # Rolled back: let the caller save them again, as save() does.
            for obj, pk in zip(objs, pks, strict=True):
                obj.pk, obj._state.adding = pk, True
            raise
        return objs

    bulk_create.alters_data = True  # type: ignore[attr-defined]


def _bound_check(name):
    earliest, latest, precision = (
        f"valid_{name}_{part}" for part in ("earliest", "latest", "precision")
    )
    undated = Q(
        **{f"{precision}__in": _UNDATED, f"{earliest}__isnull": True, f"{latest}__isnull": True}
    )
    exact = Q(**{precision: Precision.DAY, earliest: F(latest)})
    others = [p for p in Precision if p not in (*_UNDATED, Precision.DAY)]
    # The explicit NOT NULLs matter: a CHECK that evaluates to NULL passes.
    partial = Q(**{f"{precision}__in": others, f"{earliest}__lte": F(latest)})
    dated = Q(**{f"{earliest}__isnull": False, f"{latest}__isnull": False})
    return models.CheckConstraint(
        condition=undated | (dated & (exact | partial)),
        name=f"%(app_label)s_%(class)s_valid_{name}",
    )


class VersionedRecord(AuditedModel):
    """One immutable version of a fact, on two time axes.

    Validity is when the fact holds in the world; knowledge is when this system held the
    version to be true. Versions sharing a ``record_id`` describe the same fact.

    The audit fields follow the only two writes a row receives: ``created_*`` say who recorded
    the version, ``updated_*`` who last wrote it, that is, who replaced or retracted it.

    A subclass that declares ``Meta`` must inherit ``VersionedRecord.Meta``.
    """

    record_id = models.UUIDField(
        _("record id"),
        default=uuid.uuid4,
        editable=False,
        db_comment="Stable identity of the fact, shared by all its versions.",
    )

    valid_from_earliest = models.DateField(
        _("valid from earliest"),
        null=True,
        blank=True,
        db_comment="Earliest possible first valid day.",
    )
    valid_from_latest = models.DateField(
        _("valid from latest"),
        null=True,
        blank=True,
        db_comment="Latest possible first valid day (inclusive).",
    )
    valid_from_precision = models.CharField(
        _("valid from precision"),
        max_length=16,
        choices=Precision,
        db_comment="Precision of the start; open = no bound, unknown = bound not known.",
    )
    valid_to_earliest = models.DateField(
        _("valid to earliest"),
        null=True,
        blank=True,
        db_comment="Earliest possible first day no longer valid.",
    )
    valid_to_latest = models.DateField(
        _("valid to latest"),
        null=True,
        blank=True,
        db_comment="Latest possible first day no longer valid (inclusive).",
    )
    valid_to_precision = models.CharField(
        _("valid to precision"),
        max_length=16,
        choices=Precision,
        db_comment="Precision of the end; open = still valid, unknown = bound not known.",
    )

    known_from = models.DateTimeField(
        _("known from"),
        editable=False,
        db_comment="When this version was recorded; the same for a whole transaction.",
    )
    known_to = models.DateTimeField(
        _("known to"),
        null=True,
        editable=False,
        db_comment="When this version was replaced or retracted; NULL if current.",
    )
    published_on = models.DateField(
        _("published on"),
        null=True,
        blank=True,
        db_comment="Day the source published this version, if known.",
    )

    # Any: the type checker does not see the methods that the manager takes from the queryset.
    objects: Any = VersionedQuerySet.as_manager()

    class Meta:
        abstract = True
        indexes = [models.Index(fields=["record_id"])]
        constraints = [
            _bound_check("from"),
            _bound_check("to"),
            models.CheckConstraint(
                # Two dated bounds must leave at least one possible day.
                condition=Q(valid_from_earliest__isnull=True)
                | Q(valid_to_latest__isnull=True)
                | Q(valid_from_earliest__lt=F("valid_to_latest")),
                name="%(app_label)s_%(class)s_valid_not_empty",
            ),
            NoCertainOverlap(fields=["record_id"], name="%(app_label)s_%(class)s_no_conflict"),
        ]

    _MANAGED_FIELDS = frozenset(
        {
            "record_id",
            "valid_from_earliest",
            "valid_from_latest",
            "valid_from_precision",
            "valid_to_earliest",
            "valid_to_latest",
            "valid_to_precision",
            "known_from",
            "known_to",
            *AUDIT_FIELDS,
        }
    )

    def clean(self):
        super().clean()
        if {self.valid_from_precision, self.valid_to_precision} <= set(Precision):
            try:
                self.valid  # noqa: B018 - building the range checks it
            except (TypeError, ValueError) as error:
                raise ValidationError(str(error)) from error

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableHistoryError("Recorded versions cannot be updated: use correct().")
        if self.known_from is not None or self.known_to is not None:
            raise ImmutableHistoryError("known_from and known_to are set by this method.")
        using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        # Never let an explicit primary key turn the insert into an update.
        kwargs |= {"using": using, "force_insert": True}
        pk = self.pk
        try:
            with transaction.atomic(using=using):
                self.known_from = _begin_revision(type(self), using)
                super().save(*args, **kwargs)
                _enforce_version_constraints(
                    type(self)._base_manager.using(using).filter(pk=self.pk)
                )
        except BaseException:
            # The insert was rolled back: let the caller fix the version and save it again.
            self.pk, self.known_from, self._state.adding = pk, None, True
            raise

    def delete(self, *args, **kwargs):
        raise ImmutableHistoryError("Recorded versions cannot be deleted: use retract().")

    @property
    def valid(self) -> TemporalRange:
        return TemporalRange(
            *(
                PartialDate(
                    getattr(self, f"valid_{name}_earliest"),
                    getattr(self, f"valid_{name}_latest"),
                    getattr(self, f"valid_{name}_precision"),
                )
                for name in ("from", "to")
            )
        )

    @valid.setter
    def valid(self, value: TemporalRange):
        if not isinstance(value, TemporalRange):
            raise TypeError("valid must be a TemporalRange.")
        for name, bound in (("from", value.start), ("to", value.end)):
            setattr(self, f"valid_{name}_earliest", bound.earliest)
            setattr(self, f"valid_{name}_latest", bound.latest)
            setattr(self, f"valid_{name}_precision", bound.precision)

    def correct(self, *, valid: TemporalRange | None = None, **changes):
        """Replace this version because the knowledge was wrong or incomplete.

        Returns the new version. ``published_on`` is not carried over, since it describes
        the replaced version.
        """
        replacement = self._derive(valid or self.valid, changes)
        with self._revision():
            self._close()
            replacement.save(using=self._state.db)
        return replacement

    def change(self, on: date | PartialDate, **changes):
        """Record that the fact changed in the world on ``on``.

        This version is corrected to end on that date, and a new one, returned, starts there
        and keeps the original end.
        """
        if isinstance(on, PartialDate) and on.earliest is None:
            raise ValueError("A change needs a date, even an approximate one.")
        successor = self._derive(TemporalRange(on, self.valid.end), changes)
        with self._revision():
            self.correct(valid=TemporalRange(self.valid.start, on), published_on=self.published_on)
            successor.save(using=self._state.db)
        return successor

    def retract(self):
        """Stop holding this version to be true, without replacing it."""
        self._close()

    correct.alters_data = change.alters_data = retract.alters_data = True  # type: ignore[attr-defined]

    @contextmanager
    def _revision(self):
        written = {name: getattr(self, name) for name in ("known_to", "updated_by", "updated_at")}
        try:
            with transaction.atomic(using=self._state.db):
                yield
        except BaseException:
            self.__dict__.update(written)  # The database was rolled back, so is this object.
            raise

    def _derive(self, valid, changes):
        managed = self._MANAGED_FIELDS | {"pk", self._meta.pk.name, self._meta.pk.attname}
        if forbidden := managed & changes.keys():
            raise TypeError(f"Cannot set {', '.join(sorted(forbidden))}; use valid for validity.")
        values = {
            field.attname: getattr(self, field.attname)
            for field in self._meta.concrete_fields
            if field.name not in managed | {"published_on"}
            and field.name not in changes
            and field.attname not in changes
        }
        return type(self)(record_id=self.record_id, valid=valid, **values, **changes)

    def _close(self):
        using = self._state.db
        with self._revision():
            instant = _begin_revision(type(self), using)
            audit = {
                name: self._meta.get_field(name).pre_save(self, add=False)
                for name in ("updated_by", "updated_at")
            }
            # A plain queryset, since VersionedQuerySet refuses updates.
            rows = models.QuerySet(type(self), using=using).filter(pk=self.pk, known_to=None)
            if not rows.update(known_to=instant, **audit):
                raise StaleVersionError(gettext("This version is no longer the current one."))
            self.known_to = instant

    @classmethod
    def check(cls, **kwargs):
        errors = super().check(**kwargs)
        names = {constraint.name for constraint in cls._meta.constraints}
        context = {"app_label": cls._meta.app_label.lower(), "class": cls.__name__.lower()}
        expected = {c.name % context for c in VersionedRecord.Meta.constraints}
        if not expected <= names:
            errors.append(
                checks.Error(
                    "The temporal constraints are missing.",
                    hint="Declare 'class Meta(VersionedRecord.Meta)' and extend, rather than "
                    "replace, its constraints and indexes.",
                    obj=cls,
                    id="temporal_core.E001",
                )
            )
        return errors
