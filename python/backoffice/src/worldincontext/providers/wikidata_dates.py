"""The dates of Wikidata, that can be a day, a century, or long before the year 1."""

import re
from datetime import date, timedelta

from django_temporal_core import PartialDate, Precision, TemporalRange, julian_to_gregorian

_MILLENNIUM, _CENTURY, _DECADE, _YEAR, _MONTH, _DAY = range(6, 12)
#: The Julian calendar, in the answers of the service.
JULIAN = ("http://www.wikidata.org/entity/Q1985786", "Q1985786")
_MONTHS = (
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"
).split()
_ONE_DAY = timedelta(days=1)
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
    unit = int(precision)
    before = " av. J.-C." if year < 1 else ""
    if before:
        # The service counts a year 0, that history does not have, but not for a century.
        year = 1 - year if unit >= _YEAR else -year
    if unit >= _YEAR:
        return f"{year}{before}"
    if unit == _DECADE:
        return f"années {year // 10 * 10}{before}"
    if unit == _CENTURY:
        return f"{_ordinal(_hundreds(year))} siècle{before}"
    if unit == _MILLENNIUM:
        return f"{_ordinal((year - 1) // 1000 + 1)} millénaire{before}"
    return f"vers {year:,}{before}".replace(",", " ")


def oldest(dates):
    """The first of them. A decade or a century says nothing more than a year that is in it."""
    clear = [
        given
        for given in dates
        if not any(_is_within(other, given) for other in dates if int(other[1]) > int(given[1]))
    ]
    dates = clear or dates
    return min(dates, key=lambda given: (given[0], -int(given[1])))


def oldest_in_words(dates):
    try:
        return in_words(*oldest(dates)[:2]) if dates else ""
    except ValueError:
        return ""


def oldest_moment(dates):
    """The first of these dates. None if there is none, or if it is not known."""
    if not dates:
        return None
    given = oldest(dates)
    try:
        return moment(*given[:2])
    except ValueError:
        return None


def is_ancient(dates):
    return bool(dates) and oldest(dates)[0].startswith("-")


def usual_day(dates):
    """The day that the history books give, when it is one of the Julian calendar."""
    if not dates:
        return ""
    time, precision, is_julian = oldest(dates)
    if not is_julian or precision != "11" or time.startswith("-"):
        return ""
    day = in_julian(date.fromisoformat(time[:10]))
    return day and f"{day} dans le calendrier julien"


def instant(when):
    if when is None:
        return TemporalRange(PartialDate.unknown(), PartialDate.unknown())
    if when.precision == Precision.DAY:
        return TemporalRange(when, PartialDate.day(when.latest + _ONE_DAY))
    return TemporalRange(
        when, PartialDate.between(when.earliest + _ONE_DAY, when.latest + _ONE_DAY)
    )


def in_julian(day):
    """`25 octobre 1415` for 3 November 1415 of the Gregorian calendar."""
    for late in range(-2, 14):  # Days between the two calendars, from the year 1 to 2099.
        written = day - timedelta(days=late)
        if julian_to_gregorian(written.year, written.month, written.day) == day:
            number = "1er" if written.day == 1 else written.day
            return f"{number} {_MONTHS[written.month - 1]} {written.year}"
    return ""  # A 29 February that only the Julian calendar has.


def _is_within(date, vague):
    """Whether a date is in this decade or this century."""
    try:
        (year, *_), (start, *_) = _parts(date[0]), _parts(vague[0])
    except ValueError:
        return False
    if vague[1] == "8":
        return year // 10 == start // 10
    return vague[1] == "7" and _hundreds(year) == _hundreds(start)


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
