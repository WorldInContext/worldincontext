from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django_temporal_core import TemporalRange
from django_temporal_core.models import Source
from samples.data import load_population

from django_indicators.comparison import SamePopulation, compare_series
from django_indicators.models import Observation, Series, SeriesComparison, Unit

pytestmark = pytest.mark.django_db
TOLERANCE = Decimal("0.01")


@pytest.fixture
def insee():
    return load_population()[0]


def twin(series, figures=(), **changes):
    """The same series from another source, with other figures."""
    source, _ = Source.objects.get_or_create(code="check", name="Check", publisher="Check")
    names = ("indicator", "subject", "unit", "population", "dimensions")
    values = {name: getattr(series, name) for name in names}
    other = Series.objects.create(**values | {"source": source} | changes)
    for year, value in figures:
        start = TemporalRange(date(year, 1, 1), date(year, 1, 2))
        Observation.objects.create(series=other, valid=start, value=value)
    return other


def test_gaps_beyond_the_tolerance_are_listed(insee):
    close = twin(insee, [(1980, 53731000), (2020, 65269154), (1999, 1)])
    result = compare_series(insee, close, tolerance=TOLERANCE)
    assert (result.outcome, result.compared, result.gaps) == ("agreement", 2, 0)
    assert 0 < result.largest_gap < TOLERANCE
    result = compare_series(insee, close, tolerance=Decimal(0))
    assert (result.outcome, result.gaps) == ("gap", 1)
    assert result.detail == "[1980-01-01, 1980-01-02): 53731387 / 53731000 (0.00%)"


def test_a_difference_of_scope_or_date_is_not_a_gap(insee):
    world_bank = Series.objects.get(source__code="world-bank-sp.pop.totl")
    result = compare_series(insee, world_bank, tolerance=TOLERANCE)
    assert result.outcome == "not_comparable"
    assert "France métropolitaine / not stated" in result.detail
    thousands = twin(insee, unit=Unit.objects.create(code="thousand", name="Thousands"))
    assert "units" in compare_series(insee, thousands, tolerance=TOLERANCE).detail
    assert "same period" in compare_series(insee, twin(insee), tolerance=TOLERANCE).detail


def test_populations_declared_the_same_are_compared_by_the_mean_of_januaries(insee):
    january = twin(insee, [(2012, 50), (2013, 100), (2014, 200), (2015, 300), (2017, 400)])
    source = Source.objects.create(code="yearly", name="Yearly", publisher="Yearly")
    yearly = twin(insee, population="Residents", source=source)
    for year in range(2012, 2018):
        Observation.objects.create(
            series=yearly, valid=TemporalRange.whole_year(year), value=250 if year == 2014 else 1
        )
    assert "populations" in compare_series(january, yearly, tolerance=TOLERANCE).detail
    same = SamePopulation(reason="Checked.", since=2014, mean_of_januaries=True)
    result = compare_series(january, yearly, tolerance=TOLERANCE, same_population=same)
    # 2015 and 2017 lack a neighbour, and the years before 2014 are left out.
    assert (result.outcome, result.compared, result.largest_gap) == ("agreement", 1, 0)
    assert result.detail == "Checked."


def test_a_reference_of_zero_does_not_fail(insee):
    zero = twin(insee, [(2020, 0)])
    assert compare_series(zero, insee, tolerance=TOLERANCE).largest_gap == 1


def test_only_the_review_is_editable(insee, client):
    row = SeriesComparison.objects.create(reference=insee, other=twin(insee), outcome="gap")
    client.force_login(get_user_model().objects.create_superuser("root"))
    page = client.get(reverse("admin:django_indicators_seriescomparison_changelist"))
    assert page.status_code == 200
    url = reverse("admin:django_indicators_seriescomparison_change", args=[row.pk])
    form = {"is_reviewed": "on", "note": "Known revision", "outcome": "agreement"}
    assert client.post(url, form).status_code == 302
    row.refresh_from_db()
    assert (row.is_reviewed, row.note, row.outcome) == (True, "Known revision", "gap")
