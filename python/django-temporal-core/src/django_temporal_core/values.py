"""Value objects describing when something is valid, without inventing precision."""

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TypeGuard

from django.db.models import TextChoices
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _


class Precision(TextChoices):
    DAY = "day", _("Day")
    MONTH = "month", _("Month")
    YEAR = "year", _("Year")
    DECADE = "decade", _("Decade")
    CENTURY = "century", _("Century")
    APPROXIMATE = "approximate", _("Approximate")
    #: No bound at all: "since always" as a start, "still valid" as an end.
    OPEN = "open", _("Open")
    #: There may be a bound, but it is not known.
    UNKNOWN = "unknown", _("Unknown")


def _is_plain_date(value) -> TypeGuard[date]:
    return isinstance(value, date) and not isinstance(value, datetime)


@dataclass(frozen=True)
class PartialDate:
    """A day known only to lie between ``earliest`` and ``latest``, both inclusive.

    Prefer the named constructors to calling the class directly. Dates are proleptic
    Gregorian, from year 1 to 9999.
    """

    earliest: date | None
    latest: date | None
    precision: Precision

    def __post_init__(self):
        object.__setattr__(self, "precision", Precision(self.precision))
        if self.precision in (Precision.OPEN, Precision.UNKNOWN):
            if self.earliest is not None or self.latest is not None:
                raise ValueError(
                    gettext("A bound of precision '%(precision)s' carries no date.")
                    % {"precision": self.precision}
                )
            return
        if not (_is_plain_date(self.earliest) and _is_plain_date(self.latest)):
            raise TypeError(
                gettext("earliest and latest must be datetime.date values, not datetimes.")
            )
        if self.earliest > self.latest:
            raise ValueError(gettext("earliest must not be after latest."))
        if self.precision != Precision.APPROXIMATE:
            expected = _granule(self.earliest, self.precision)
            if (self.earliest, self.latest) != expected:
                raise ValueError(
                    gettext("%(earliest)s..%(latest)s is not exactly one %(precision)s.")
                    % {
                        "earliest": self.earliest,
                        "latest": self.latest,
                        "precision": self.precision,
                    }
                )

    def __str__(self):
        if self.precision == Precision.OPEN:
            return ".."
        if self.precision == Precision.UNKNOWN:
            return "?"
        if self.precision == Precision.DAY:
            return self.earliest.isoformat()
        if self.precision == Precision.MONTH:
            return self.earliest.isoformat()[:7]
        if self.precision == Precision.YEAR:
            return self.earliest.isoformat()[:4]
        return f"{self.earliest}~{self.latest}"

    @classmethod
    def day(cls, value: date):
        return cls(value, value, Precision.DAY)

    @classmethod
    def month(cls, year: int, month: int):
        return cls(*_granule(date(year, month, 1), Precision.MONTH), Precision.MONTH)

    @classmethod
    def year(cls, year: int):
        return cls(*_granule(date(year, 1, 1), Precision.YEAR), Precision.YEAR)

    @classmethod
    def decade(cls, first_year: int):
        """``decade(1980)`` is 1980 to 1989."""
        if first_year % 10:
            raise ValueError("A decade is named by its first year, such as 1980.")
        return cls(*_granule(date(first_year, 1, 1), Precision.DECADE), Precision.DECADE)

    @classmethod
    def century(cls, number: int):
        """``century(19)`` is 1801 to 1900."""
        first_day = date((number - 1) * 100 + 1, 1, 1)
        return cls(*_granule(first_day, Precision.CENTURY), Precision.CENTURY)

    @classmethod
    def between(cls, earliest: date, latest: date):
        """An approximate date, such as "around 1850", with explicit limits."""
        return cls(earliest, latest, Precision.APPROXIMATE)

    @classmethod
    def open(cls):
        return cls(None, None, Precision.OPEN)

    @classmethod
    def unknown(cls):
        return cls(None, None, Precision.UNKNOWN)


def _granule(day: date, precision: Precision) -> tuple[date, date]:
    """First and last day of the calendar unit containing ``day``."""
    if precision == Precision.DAY:
        return day, day
    if precision == Precision.MONTH:
        last = calendar.monthrange(day.year, day.month)[1]
        return day.replace(day=1), day.replace(day=last)
    if precision == Precision.YEAR:
        first, last = day.year, day.year
    elif precision == Precision.DECADE:
        first = day.year - day.year % 10
        last = first + 9
    else:
        first = (day.year - 1) // 100 * 100 + 1
        last = first + 99
    return date(first, 1, 1), date(last, 12, 31)


@dataclass(frozen=True)
class TemporalRange:
    """A half-open validity interval ``[start, end)``.

    ``start`` is the first valid day and ``end`` the first day that is no longer valid.
    A plain ``date`` means day precision. ``None`` is refused because it does not say
    whether the bound is open or unknown.
    """

    start: PartialDate
    end: PartialDate

    def __init__(self, start: date | PartialDate, end: date | PartialDate):
        for name, value in (("start", start), ("end", end)):
            if _is_plain_date(value):
                object.__setattr__(self, name, PartialDate.day(value))
            elif not isinstance(value, PartialDate):
                raise TypeError(
                    gettext(
                        "%(name)s must be a date or a PartialDate; use PartialDate.open() or "
                        "PartialDate.unknown() when there is no date."
                    )
                    % {"name": name}
                )
            else:
                object.__setattr__(self, name, value)
        if self.start.earliest and self.end.latest and self.start.earliest >= self.end.latest:
            raise ValueError(gettext("The range is empty: it cannot start on or after its end."))

    def __str__(self):
        return f"[{self.start}, {self.end})"

    @classmethod
    def whole_year(cls, year: int):
        """Exactly the calendar year, such as the period of an annual statistic.

        Unlike ``PartialDate.year``, nothing is uncertain here.
        """
        return cls(date(year, 1, 1), date(year + 1, 1, 1))


def julian_to_gregorian(year: int, month: int, day: int) -> date:
    """Convert a Julian calendar date to the proleptic Gregorian date used everywhere here."""
    leap = year % 4 == 0
    days_in_month = 29 if month == 2 and leap else calendar.monthrange(2001, month)[1]
    if year < 1 or not 1 <= day <= days_in_month:
        raise ValueError("Invalid Julian calendar date.")
    # Days since Julian 0001-01-01, which is Gregorian 0000-12-30 (ordinal -1).
    month_lengths = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    elapsed = (year - 1) * 365 + (year - 1) // 4 + sum(month_lengths[: month - 1]) + day - 1
    ordinal = elapsed - 1
    if ordinal < 1:
        raise ValueError("The Gregorian equivalent is before year 1, which is not supported.")
    return date(1, 1, 1) + timedelta(days=ordinal - 1)
