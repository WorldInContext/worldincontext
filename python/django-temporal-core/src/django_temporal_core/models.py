import uuid
from datetime import date, datetime

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, DateTimeRangeField, RangeOperators
from django.contrib.postgres.functions import TransactionNow
from django.contrib.postgres.indexes import GistIndex
from django.core import checks
from django.db import models, transaction
from django.db.models import Case, F, Func, Q, Value, When
from django.db.models.expressions import DatabaseDefault
from django.utils import timezone

from .exceptions import ConcurrentRevisionError, ImmutableHistoryError, StaleVersionError
from .values import PartialDate, Precision, TemporalRange

_UNDATED = [Precision.OPEN, Precision.UNKNOWN]


def _half_open(function, start, end, output_field):
    return Func(start, end, Value("[)"), function=function, output_field=output_field)


def _check_valid_at(value):
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError("valid_at must be a datetime.date.")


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
            known = self.filter(known_range__contains=known_at)
        return known.filter(valid_possible__contains=valid_at)

    def with_certainty(self, valid_at):
        """Annotate ``certainly_valid``: False when validity on that day is only possible."""
        _check_valid_at(valid_at)
        return self.annotate(certainly_valid=Q(valid_certain__contains=valid_at))

    def update(self, **kwargs):
        raise ImmutableHistoryError("Recorded versions cannot be updated: use correct().")

    update.alters_data = True

    def delete(self):
        raise ImmutableHistoryError("Recorded versions cannot be deleted: use retract().")

    delete.alters_data = True
    delete.queryset_only = True

    def bulk_create(self, objs, *args, update_conflicts=False, **kwargs):
        if update_conflicts:
            raise ImmutableHistoryError("bulk_create() cannot overwrite recorded versions.")
        return super().bulk_create(objs, *args, **kwargs)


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


class VersionedRecord(models.Model):
    """One immutable version of a fact, on two time axes.

    Validity is when the fact holds in the world; knowledge is when this system held the
    version to be true. Versions sharing a ``record_id`` describe the same fact.
    A subclass that declares ``Meta`` must inherit ``VersionedRecord.Meta``.
    """

    record_id = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        db_comment="Stable identity of the fact, shared by all its versions.",
    )

    valid_from_earliest = models.DateField(
        null=True, blank=True, db_comment="Earliest possible first valid day."
    )
    valid_from_latest = models.DateField(
        null=True, blank=True, db_comment="Latest possible first valid day (inclusive)."
    )
    valid_from_precision = models.CharField(
        max_length=16,
        choices=Precision,
        db_comment="Precision of the start; open = no bound, unknown = bound not known.",
    )
    valid_to_earliest = models.DateField(
        null=True, blank=True, db_comment="Earliest possible first day no longer valid."
    )
    valid_to_latest = models.DateField(
        null=True, blank=True, db_comment="Latest possible first day no longer valid (inclusive)."
    )
    valid_to_precision = models.CharField(
        max_length=16,
        choices=Precision,
        db_comment="Precision of the end; open = still valid, unknown = bound not known.",
    )
    valid_possible = models.GeneratedField(
        expression=_half_open(
            "daterange", "valid_from_earliest", "valid_to_latest", DateRangeField()
        ),
        output_field=DateRangeField(),
        db_persist=True,
        db_comment="Days on which the fact may be valid.",
    )
    valid_certain = models.GeneratedField(
        expression=Case(
            When(
                Q(valid_from_precision=Precision.UNKNOWN)
                | Q(valid_to_precision=Precision.UNKNOWN)
                | Q(valid_from_latest__gte=F("valid_to_earliest")),
                then=Func(template="'empty'::daterange", output_field=DateRangeField()),
            ),
            default=_half_open(
                "daterange", "valid_from_latest", "valid_to_earliest", DateRangeField()
            ),
        ),
        output_field=DateRangeField(),
        db_persist=True,
        db_comment="Days on which the fact is certainly valid; empty if there are none.",
    )

    known_from = models.DateTimeField(
        db_default=TransactionNow(),
        editable=False,
        db_comment="Start of the transaction that recorded this version.",
    )
    known_to = models.DateTimeField(
        null=True,
        editable=False,
        db_comment="When this version was replaced or retracted; NULL if current.",
    )
    known_range = models.GeneratedField(
        expression=_half_open("tstzrange", "known_from", "known_to", DateTimeRangeField()),
        output_field=DateTimeRangeField(),
        db_persist=True,
        db_comment="Period during which the system held this version to be true.",
    )
    published_on = models.DateField(
        null=True,
        blank=True,
        db_comment="Day the source published this version, if known.",
    )

    objects = VersionedQuerySet.as_manager()

    class Meta:
        abstract = True
        indexes = [GistIndex(fields=["valid_possible", "known_range"])]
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
            ExclusionConstraint(
                name="%(app_label)s_%(class)s_no_conflict",
                expressions=[
                    ("record_id", RangeOperators.EQUAL),
                    ("valid_certain", RangeOperators.OVERLAPS),
                    ("known_range", RangeOperators.OVERLAPS),
                ],
            ),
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
            "valid_possible",
            "valid_certain",
            "known_from",
            "known_to",
            "known_range",
        }
    )

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableHistoryError("Recorded versions cannot be updated: use correct().")
        if not isinstance(self.known_from, DatabaseDefault) or self.known_to is not None:
            raise ImmutableHistoryError("known_from and known_to are set by the database.")
        # Never let an explicit primary key turn the insert into an update.
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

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
        with transaction.atomic(using=self._state.db):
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
        with transaction.atomic(using=self._state.db):
            self.correct(valid=TemporalRange(self.valid.start, on), published_on=self.published_on)
            successor.save(using=self._state.db)
        return successor

    def retract(self):
        """Stop holding this version to be true, without replacing it."""
        self._close()

    correct.alters_data = change.alters_data = retract.alters_data = True

    def _derive(self, valid, changes):
        managed = self._MANAGED_FIELDS | {"pk", self._meta.pk.name, self._meta.pk.attname}
        if forbidden := managed & changes.keys():
            raise TypeError(f"Cannot set {', '.join(sorted(forbidden))}; use valid for validity.")
        values = {
            field.attname: getattr(self, field.attname)
            for field in self._meta.concrete_fields
            if field.name not in managed | {"published_on"}
            and not field.generated
            and field.name not in changes
            and field.attname not in changes
        }
        return type(self)(record_id=self.record_id, valid=valid, **values, **changes)

    def _close(self):
        # A plain queryset: VersionedQuerySet refuses updates. The filters are checked again by
        # PostgreSQL after waiting for a concurrent revision, so only one of them can win.
        rows = models.QuerySet(type(self), using=self._state.db).filter(pk=self.pk)
        closed = rows.filter(known_to=None, known_from__lte=TransactionNow()).update(
            known_to=TransactionNow()
        )
        if not closed:
            if rows.filter(known_to=None).exists():
                raise ConcurrentRevisionError("Recorded after this transaction began; retry.")
            raise StaleVersionError("This version is no longer the current one.")
        self.refresh_from_db(fields=["known_to", "known_range"])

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
