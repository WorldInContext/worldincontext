from datetime import date, datetime

import pytest

from django_temporal_core import PartialDate, Precision, TemporalRange, julian_to_gregorian


@pytest.mark.parametrize(
    ("value", "earliest", "latest"),
    [
        (PartialDate.day(date(1980, 6, 1)), date(1980, 6, 1), date(1980, 6, 1)),
        (PartialDate.month(1980, 2), date(1980, 2, 1), date(1980, 2, 29)),
        (PartialDate.year(1980), date(1980, 1, 1), date(1980, 12, 31)),
        (PartialDate.decade(1980), date(1980, 1, 1), date(1989, 12, 31)),
        (PartialDate.century(19), date(1801, 1, 1), date(1900, 12, 31)),
        (PartialDate.century(1), date(1, 1, 1), date(100, 12, 31)),
        (PartialDate.open(), None, None),
        (PartialDate.unknown(), None, None),
    ],
)
def test_partial_date_limits(value, earliest, latest):
    assert (value.earliest, value.latest) == (earliest, latest)


def test_open_and_unknown_differ():
    assert PartialDate.open() != PartialDate.unknown()


@pytest.mark.parametrize(
    "args",
    [
        (date(1980, 1, 1), date(1980, 6, 1), Precision.YEAR),
        (date(1980, 1, 2), date(1980, 1, 1), Precision.APPROXIMATE),
        (date(1980, 1, 1), None, Precision.OPEN),
        (date(1980, 1, 1), date(1980, 1, 1), "week"),
    ],
)
def test_partial_date_rejects_inconsistent_values(args):
    with pytest.raises(ValueError):
        PartialDate(*args)


@pytest.mark.parametrize("value", [None, datetime(1980, 1, 1), "1980"])
def test_range_rejects_ambiguous_bounds(value):
    with pytest.raises(TypeError):
        TemporalRange(date(1970, 1, 1), value)


def test_range_rejects_empty():
    with pytest.raises(ValueError):
        TemporalRange(date(1980, 1, 1), date(1980, 1, 1))


def test_whole_year_is_exact():
    assert TemporalRange.whole_year(2020) == TemporalRange(date(2020, 1, 1), date(2021, 1, 1))


@pytest.mark.parametrize(
    ("julian", "gregorian"),
    [
        ((1582, 10, 5), date(1582, 10, 15)),
        ((1917, 10, 25), date(1917, 11, 7)),
        ((1900, 2, 29), date(1900, 3, 13)),
        ((1066, 10, 14), date(1066, 10, 20)),
        ((200, 3, 1), date(200, 3, 1)),
        ((1, 1, 3), date(1, 1, 1)),
    ],
)
def test_julian_to_gregorian(julian, gregorian):
    assert julian_to_gregorian(*julian) == gregorian


@pytest.mark.parametrize("julian", [(1, 1, 1), (1901, 2, 29), (1900, 4, 31), (0, 1, 1)])
def test_julian_to_gregorian_rejects(julian):
    with pytest.raises(ValueError):
        julian_to_gregorian(*julian)


@pytest.mark.parametrize(
    ("start", "end", "text"),
    [
        (PartialDate.year(1980), PartialDate.open(), "[1980, ..)"),
        (PartialDate.month(980, 2), PartialDate.unknown(), "[0980-02, ?)"),
        (PartialDate.century(19), date(1950, 1, 1), "[1801-01-01~1900-12-31, 1950-01-01)"),
    ],
)
def test_text(start, end, text):
    assert str(TemporalRange(start, end)) == text
