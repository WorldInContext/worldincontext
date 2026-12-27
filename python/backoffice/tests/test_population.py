import json
from datetime import date

import pytest
from django.core.management import CommandError, call_command
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import CoverageRecord, SourceRule
from django_data_coverage.ranking import SourceRanking
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_indicators.models import Observation, SeriesComparison
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.insee import InseePopulationProvider

SERIES = '<Series IDBANK="{}" FREQ="A" UNIT_MEASURE="{}" UNIT_MULT="0" LAST_UPDATE="2026-01-13">{}</Series>'  # noqa: E501
FIGURE = '<Obs TIME_PERIOD="{}" OBS_VALUE="{}" OBS_STATUS="{}"/>'


def insee(whole, mainland=((1980, 53731387, "A"),), unit="INDIVIDUS"):
    series = [
        SERIES.format(idbank, unit, "".join(FIGURE.format(*figure) for figure in figures))
        for idbank, figures in (("000067670", mainland), ("001641586", whole))
    ]
    return f"<m:Data xmlns:m='x'>{''.join(series)}</m:Data>"


def world_bank(*figures):
    rows = [
        {"countryiso3code": code, "date": year, "value": value, "country": {"value": code}}
        for code, year, value in figures
    ]
    return json.dumps([{"pages": 1, "lastupdated": "2026-12-16"}, rows])


@pytest.fixture
def files(tmp_path, settings, monkeypatch):
    """Small answers with the form of the real ones: no test uses the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    answers = {
        "insee": insee([(2020, 67441850, "A"), (2026, 69081996, "P"), (1981, "NaN", "O")]),
        "worldbank": world_bank(
            ("FRA", "2020", 67601110), ("DEU", "2020", 83160871), ("DEU", "2021", None),
            ("AFE", "2020", 5), ("", "2020", 7),
        ),
    }  # fmt: skip

    def fake_download(url, path, sha256=""):
        text = answers["insee" if "insee" in url else "worldbank"]
        path.write_text(text)
        return f"{hash(text):x}".strip("-").zfill(64)

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    return answers


@pytest.fixture
def countries(world_loaded):
    scheme = CodeScheme.objects.create(key="iso-3166-1-alpha-3", name="ISO")
    found = {}
    for code in ("FRA", "DEU"):
        found[code] = Territory.objects.create(label=code)
        TerritoryCode.objects.create(
            territory=found[code],
            scheme=scheme,
            code=code,
            source="test",
            valid=TemporalRange(PartialDate.day(date(2025, 1, 1)), PartialDate.open()),
        )
    return found


def test_the_official_source_is_the_reference_of_its_country_only(files, countries):
    call_command("run_pipeline", "insee-population", "world-bank-population")
    ranking = SourceRanking("population", "territory")
    both = ["world-bank-population", "insee-population"]
    france = ranking.rank(str(countries["FRA"].pk), both)
    assert [(s.code, s.role, s.is_official) for s in france] == [
        ("insee-population", "reference", True),
        ("world-bank-population", "validation", False),
    ]
    (germany,) = ranking.rank(str(countries["DEU"].pk), both[:1])
    assert (germany.role, germany.is_official) == ("reference", False)
    assert {c.outcome for c in SeriesComparison.objects.all()} == {"not_comparable"}

    figures = Observation.objects.filter(series__source__code="insee-population")
    assert set(figures.values_list("value", "status", "published_on")) == {
        (53731387, "reported", date(2026, 1, 13)),
        (67441850, "reported", date(2026, 1, 13)),
        (69081996, "provisional", date(2026, 1, 13)),
    }
    # The widest area is shown first.
    assert "Mayotte" in figures.order_by("series_id")[0].series.population
    # Groups of countries are listed, not guessed.
    assert [issue.key for issue in Issue.objects.all()] == ["country/AFE"]
    covered = CoverageRecord.objects.filter(dataset__code="world-bank-population")
    assert covered.count() == 2


def test_a_new_edition_revises_the_figures_and_keeps_the_rules(files, countries):
    call_command("run_pipeline", "insee-population")
    SourceRule.objects.update(position=3)
    files["insee"] = insee([(2020, 67441851, "A"), (2026, 69081996, "A")])
    call_command("run_pipeline", "insee-population")
    run = Run.objects.filter(pipeline__code="insee-population").first()
    assert (run.created, run.updated, run.withdrawn, run.unchanged) == (0, 2, 0, 1)
    revised = Observation.objects.get(value=67441851)
    assert Observation.objects.get(value=67441850).record_id == revised.record_id
    assert SourceRule.objects.get().position == 3


def test_without_the_borders_the_import_says_what_to_do(files, db):
    with pytest.raises(CommandError, match="Needs first: natural-earth"):
        call_command("run_pipeline", "insee-population")
    assert not Observation.objects.exists()


def test_a_series_that_changed_meaning_is_refused(tmp_path):
    path = tmp_path / "a.xml"
    path.write_text(insee([(2020, 67441, "A")], unit="MILLIERS"))
    found = list(InseePopulationProvider().read(path))
    assert [item.key for item in found] == ["001641586", "000067670"]
    path.write_text(insee([(2020, 67441850, "?")], mainland=[(2020, "abc", "A")]))
    assert all("Unreadable" in item.reason for item in InseePopulationProvider().read(path))


def test_the_mean_of_two_januaries_is_checked_against_the_world_bank(files, countries):
    files["insee"] = insee(
        [(2013, 60000000, "A"), (2014, 60000000, "A"), (2020, 67441850, "A"),
         (2021, 67697091, "A"), (2022, 67957053, "A")]
    )  # fmt: skip
    files["worldbank"] = world_bank(
        ("FRA", "2013", 1), ("FRA", "2020", 67601110), ("FRA", "2021", 70000000)
    )
    call_command("run_pipeline", "insee-population", "world-bank-population")
    whole = SeriesComparison.objects.get(reference__population__contains="Mayotte")
    assert (whole.outcome, whole.compared, whole.gaps) == ("gap", 2, 1)
    assert "Saint-Martin" in whole.detail
    assert "[2021-01-01, 2022-01-01): 67827072 / 70000000 (3.20%)" in whole.detail
    mainland = SeriesComparison.objects.get(reference__population__contains="métropolitaine")
    assert mainland.outcome == "not_comparable"
