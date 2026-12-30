"""The dates of Wikidata, that can be a day, a century, or long before the year 1."""

import re
from datetime import date

from django_temporal_core import PartialDate

_MILLENNIUM, _CENTURY, _DECADE, _YEAR, _MONTH, _DAY = range(6, 12)
_ROMAN = ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def moment(time: str, precision: str) -> PartialDate | None:
    """A date as precise as it is known. None if it is before the year 1."""
    year, month, day = _parts(time)
    if year < 1:
        return None
    match int(precision):
        case 11:
            return PartialDate.day(date(year, month, day))
        case 10:
            return PartialDate.month(year, month)
        case 9:
            return PartialDate.year(year)
        case 8:
            # The first decade starts at the year 1: it has no year 0.
            return PartialDate.decade(year // 10 * 10) if year >= 10 else PartialDate.year(year)
        case 7:
            return PartialDate.century(_hundreds(year))
        case 6:
            first = (year - 1) // 1000 * 1000 + 1
            return PartialDate.between(date(first, 1, 1), date(first + 999, 12, 31))
    raise ValueError(f"the date is too imprecise, around {year}.")


def in_words(time: str, precision: str) -> str:
    """`1163`, `années 1850`, `XIIe siècle`, `447 av. J.-C.`"""
    year, _, _ = _parts(time)
    precision = int(precision)
    before = " av. J.-C." if year < 1 else ""
    if before:
        # The service counts a year 0, that history does not have, but not for a century.
        year = 1 - year if precision >= _YEAR else -year
    if precision >= _YEAR:
        return f"{year}{before}"
    if precision == _DECADE:
        return f"années {year // 10 * 10}{before}"
    if precision == _CENTURY:
        return f"{_ordinal(_hundreds(year))} siècle{before}"
    if precision == _MILLENNIUM:
        return f"{_ordinal((year - 1) // 1000 + 1)} millénaire{before}"
    return f"vers {year:,}{before}".replace(",", " ")


def _parts(time):
    match = re.fullmatch(r"(-?\d+)-(\d\d)-(\d\d)T.*", time)
    if match is None:
        raise ValueError("the date is not known.")
    return tuple(int(part) for part in match.groups())


def _hundreds(year):
    return (year - 1) // 100 + 1


def _ordinal(number):
    if number == 1:
        return "Ier"
    text = ""
    for value, letters in _ROMAN:
        while number >= value:
            text += letters
            number -= value
    return f"{text}e"
