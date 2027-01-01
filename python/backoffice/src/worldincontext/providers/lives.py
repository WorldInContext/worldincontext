"""Births and deaths as institutions write them."""

import re
from datetime import date, timedelta

from django_temporal_core import PartialDate, Precision

_WRITTEN = re.compile(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?")
_DAY = timedelta(days=1)


def written(text):
    """`1867-11-07`, `1867-11`, or `1943-00-00` when only the year is known. None otherwise."""
    match = _WRITTEN.fullmatch(text or "")
    year, month, day = (int(part or 0) for part in match.groups()) if match else (0, 0, 0)
    if not year:
        return None
    if month and day:
        return PartialDate.day(date(year, month, day))
    return PartialDate.month(year, month) if month else PartialDate.year(year)


def end_of_life(died):
    """The end of a life is not included: it is the day after the death."""
    return PartialDate.day(died.latest + _DAY) if died.precision == Precision.DAY else died
