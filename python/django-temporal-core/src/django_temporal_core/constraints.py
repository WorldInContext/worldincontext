"""Rules between versions, declared in ``Meta.constraints`` and enforced by this package.

No SQL constraint can express them on every database, so they produce none. Instead,
``VersionedRecord`` checks them after each insert while holding a write lock, and forms check
them through ``validate_constraints()``.
"""

from django.core.exceptions import ValidationError
from django.db import DEFAULT_DB_ALIAS
from django.db.models import BaseConstraint, Exists, F, OuterRef, Q
from django.db.models.lookups import IsNull
from django.utils.translation import gettext_lazy as _

from .exceptions import ConflictingVersionError
from .values import Precision


def _compare(column, lookup, value):
    """``column <lookup> value``, where NULL on either side means there is no limit."""
    if value is None:
        return Q()
    condition = Q(**{f"{column}__isnull": True}) | Q(**{f"{column}__{lookup}": value})
    if isinstance(value, OuterRef):
        condition |= Q(IsNull(value, True))
    return condition


def _same(column, value):
    """``column = value``, where NULL equals NULL."""
    if value is None:
        return Q(**{f"{column}__isnull": True})
    condition = Q(**{column: value})
    if isinstance(value, OuterRef):
        condition |= Q(IsNull(value, True), **{f"{column}__isnull": True})
    return condition


class VersionConstraint(BaseConstraint):
    """Forbid versions with equal ``fields`` from conflicting while held true together."""

    default_violation_error_message = _(
        "Another current version conflicts with this one (%(name)s)."
    )

    def __init__(self, *, fields, name, violation_error_code=None, violation_error_message=None):
        self.fields = tuple(fields)
        super().__init__(
            name=name,
            violation_error_code=violation_error_code,
            violation_error_message=violation_error_message,
        )

    def conflict(self, value_of):
        """Condition on another version, given the values of this one, or None if impossible."""
        raise NotImplementedError

    def _group(self, value_of):
        condition = Q()
        for name in self.fields:
            value = value_of(name)
            if value is None:
                return None  # As in SQL, a missing value is equal to nothing.
            condition &= Q(**{name: value})
        return condition

    def enforce(self, rows):
        """Raise if a version of the queryset ``rows`` conflicts with any other version."""
        model = rows.model
        others = (
            model._base_manager.using(rows.db)
            .filter(
                self._group(lambda name: OuterRef(model._meta.get_field(name).attname)),
                self.conflict(OuterRef),
            )
            .filter(
                _compare("known_from", "lt", OuterRef("known_to")),
                _compare("known_to", "gt", OuterRef("known_from")),
            )
            .exclude(pk=OuterRef("pk"))
        )
        if rows.filter(self._eligible(), Exists(others)).exists():
            raise ConflictingVersionError(self.get_violation_error_message())

    def _eligible(self):
        """Condition for a version to be able to conflict with another."""
        return Q()

    def validate(self, model, instance, exclude=None, using=DEFAULT_DB_ALIAS):
        if exclude and not exclude.isdisjoint(self.fields):
            return
        group = self._group(lambda name: getattr(instance, model._meta.get_field(name).attname))
        conflict = self.conflict(lambda name: getattr(instance, name))
        if group is None or conflict is None:
            return
        # A version being validated is about to be recorded: only current ones can conflict.
        rivals = model._base_manager.using(using).filter(group, conflict, known_to=None)
        if not instance._state.adding:
            rivals = rivals.exclude(pk=instance.pk)
        if rivals.exists():
            raise ValidationError(
                self.get_violation_error_message(), code=self.violation_error_code
            )

    # The three methods Django calls to build the schema: nothing to create.
    def constraint_sql(self, model, schema_editor):
        return None

    create_sql = remove_sql = constraint_sql

    def deconstruct(self):
        path, args, kwargs = super().deconstruct()
        return path, args, {**kwargs, "fields": self.fields}

    def __eq__(self, other):
        if type(other) is type(self):
            return self.deconstruct() == other.deconstruct()
        return NotImplemented

    __hash__ = BaseConstraint.__hash__


class NoCertainOverlap(VersionConstraint):
    """No day on which two such versions are both certainly valid.

    They may both be possible, for instance during an uncertain year of transition.
    """

    def _eligible(self):
        return (
            ~Q(valid_from_precision=Precision.UNKNOWN)
            & ~Q(valid_to_precision=Precision.UNKNOWN)
            & (
                Q(valid_from_latest__isnull=True)
                | Q(valid_to_earliest__isnull=True)
                | Q(valid_from_latest__lt=F("valid_to_earliest"))
            )
        )

    def conflict(self, value_of):
        start, end = value_of("valid_from_latest"), value_of("valid_to_earliest")
        if not isinstance(start, OuterRef):
            precisions = {value_of("valid_from_precision"), value_of("valid_to_precision")}
            if Precision.UNKNOWN in precisions or (start and end and start >= end):
                return None
        return (
            self._eligible()
            & _compare("valid_from_latest", "lt", end)
            & _compare("valid_to_earliest", "gt", start)
        )


class OnePerPeriod(VersionConstraint):
    """At most one such version for exactly the same possible period.

    Different periods may overlap, such as a year and its quarters.
    """

    def conflict(self, value_of):
        return _same("valid_from_earliest", value_of("valid_from_earliest")) & _same(
            "valid_to_latest", value_of("valid_to_latest")
        )
