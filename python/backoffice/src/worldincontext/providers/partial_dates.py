"""Dates given as a year, sometimes with a month and a day."""

from datetime import date, timedelta

from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.values import Precision


def partial_date(year, month=None, day=None):
    """0 and None both mean that the month or the day is not known."""
    if year < 1:
        raise ValueError("before the year 1, which is not supported yet.")
    if not month:
        return PartialDate.year(year)
    return PartialDate.day(date(year, month, day)) if day else PartialDate.month(year, month)


def day_after(first, last):
    """The first day after an event, that lasts at least one day."""
    one = timedelta(days=1)
    if last.precision == Precision.DAY:
        return PartialDate.day(last.latest + one)
    earliest = max(last.earliest, first.earliest) + one
    return PartialDate.between(earliest, max(earliest, last.latest + one))


def moment(day):
    """The validity of what happened in one day, even if that day is not known exactly."""
    return TemporalRange(day, day_after(day, day))
