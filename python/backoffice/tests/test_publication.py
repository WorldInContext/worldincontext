from datetime import date, timedelta
from pathlib import Path

import pytest
from django.core.management import call_command
from django_data_coverage.models import CoverageRecord, Dataset
from django_indicators.models import Observation
from django_temporal_core import PartialDate, TemporalRange
from samples.data import load_population

from worldincontext.publication import publish

CATALOG = Path(__file__).parents[3] / "contracts" / "worldincontext" / "v1" / "catalog.toml"


def periods():
    records = CoverageRecord.objects.order_by("valid_from")
    return list(records.values_list("subject_key", "valid_from", "valid_to", "stage"))


@pytest.mark.django_db
def test_coverage_follows_the_current_figures():
    _, series = load_population(key="some-territory")
    publish(series.source, granularity="country")
    assert periods() == [
        ("some-territory", date(1980, 1, 1), date(1981, 1, 1), "published"),
        ("some-territory", date(2020, 1, 1), date(2021, 1, 1), "published"),
    ]
    assert Dataset.objects.get().code == series.source.code

    series.observations.get(valid_from_earliest=date(1980, 1, 1)).retract()
    publish(series.source, granularity="country", stage="validated")
    assert periods() == [("some-territory", date(2020, 1, 1), date(2021, 1, 1), "validated")]


@pytest.mark.django_db
def test_only_the_certain_days_are_covered():
    _, series = load_population()
    Observation.objects.create(
        series=series,
        value=1,
        valid=TemporalRange(PartialDate.year(1900), PartialDate.year(1910)),
    )
    Observation.objects.create(
        series=series,
        value=2,
        valid=TemporalRange(PartialDate.year(1850), PartialDate.unknown()),
    )
    publish(series.source, granularity="country")
    assert periods()[0][1:3] == (date(1900, 12, 31), date(1910, 1, 1))


@pytest.mark.django_db
def test_a_figure_of_one_day_stands_until_the_next_for_a_year():
    series, _ = load_population()
    for day in (date(1904, 2, 29), date(1950, 1, 1), date(1950, 3, 1)):
        valid = TemporalRange(day, day + timedelta(days=1))
        Observation.objects.create(series=series, value=1, valid=valid)
    publish(series.source, granularity="country")
    assert [period[1:3] for period in periods()][:2] == [
        (date(1904, 2, 29), date(1905, 2, 28)),
        # The first of the two until the second, that stands for a year.
        (date(1950, 1, 1), date(1951, 3, 1)),
    ]


def test_the_manifest_is_up_to_date():
    call_command("export_manifest", CATALOG, check=True)


@pytest.mark.django_db
def test_figures_that_follow_each_other_are_one_period():
    series, _ = load_population(key="some-territory")
    for year in (1981, 1982, 1984):
        valid = TemporalRange(date(year, 1, 1), date(year + 1, 1, 1))
        Observation.objects.create(series=series, value=1, valid=valid)
    publish(series.source, granularity="country")
    expected = [
        (date(1980, 1, 1), date(1983, 1, 1)),
        (date(1984, 1, 1), date(1985, 1, 1)),
        (date(2020, 1, 1), date(2021, 1, 1)),
    ]
    assert [period[1:3] for period in periods()] == expected


@pytest.mark.django_db
def test_a_former_coverage_is_merged_once(capsys):
    dataset = Dataset.objects.create(code="old", name="Old")

    def record(start, end, **values):
        values = {"domain": "population", "subject_kind": "territory", "subject_key": "a"} | values
        start, end = (None if year is None else date(year, 1, 1) for year in (start, end))
        return CoverageRecord(**{"stage": "published"} | values, valid_from=start, valid_to=end)

    dataset.replace_coverage(
        [
            record(None, 1980),
            record(1980, 1981),
            record(1985, 1990),
            record(1986, 1987),
            record(1990, None),
            # Each of these says something else.
            record(1981, 1985, is_complete=False),
            record(1981, 1985, audience="staff"),
            record(1981, 1985, subject_key="b"),
        ]
    )
    call_command("merge_coverage")
    assert capsys.readouterr().out.splitlines()[-1] == "8 periods, now 5."
    plain = CoverageRecord.objects.filter(subject_key="a", is_complete=True, audience="")
    assert list(plain.values_list("valid_from", "valid_to")) == [
        (date(1985, 1, 1), None),
        (None, date(1981, 1, 1)),
    ]
    kept = set(CoverageRecord.objects.values_list("pk", flat=True))
    call_command("merge_coverage")
    assert set(CoverageRecord.objects.values_list("pk", flat=True)) == kept
