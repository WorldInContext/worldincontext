"""Diseases, from small files with the form of the real ones: no test uses the network."""

import json
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_data_coverage.models import CoverageRecord, SourceRule
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_indicators.models import IndicatorDisplay, Observation
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.gaps.pipelines import _expected
from worldincontext.providers import johns_hopkins, robert_koch, sante_publique_france
from worldincontext.society.health.months import ends_of_months, of_each_month


def summary(records):
    """The figures, and the keys of what was set aside."""
    records = list(records)
    figures = {r.key: float(r.value) for r in records if not isinstance(r, Rejection)}
    return figures, [r.key for r in records if isinstance(r, Rejection)]


def archive(path, files):
    with zipfile.ZipFile(path, "w") as file:
        for name, content in files.items():
            file.writestr(name, content)
    return path


def table(*rows, delimiter=","):
    return "\n".join(delimiter.join(map(str, row)) for row in rows)


def test_a_month_counts_only_when_the_source_has_its_last_day():
    days = [date(2020, 1, 30) + timedelta(days=n) for n in range(40)]
    ends = ends_of_months(days)
    assert ends == [date(2020, 1, 31), date(2020, 2, 29)]


def test_a_total_that_stops_changing_is_not_read_as_no_case():
    ends = [date(2020, 1, 31), date(2020, 2, 29), date(2020, 3, 31), date(2020, 4, 30)]
    totals = dict(zip(ends, (5, 5, 9, 9), strict=True))
    # The month in the middle is a real zero, as the source reported again after it.
    assert list(of_each_month(totals, ends).values()) == [5, 0, 4]
    assert list(of_each_month(totals, ends, keep_last=True).values()) == [5, 0, 4, 0]
    assert of_each_month(dict.fromkeys(ends, 0), ends) == {}


# Johns Hopkins University

PLACES = table(
    ("UID", "iso2", "iso3", "FIPS", "Admin2", "Province_State", "Country_Region", "Population"),
    (156, "CN", "CHN", "", "", "", "China", 1000000),
    (15601, "CN", "CHN", "", "", "Hubei", "China", 10),
    (344, "HK", "HKG", "", "", "Hong Kong", "China", 200000),
    (383, "XK", "XKS", "", "", "", "Kosovo", 100000),
    (9999, "", "", "", "", "", "Diamond Princess", ""),
    (10, "AQ", "ATA", "", "", "", "Antarctica", ""),
    (84000009, "US", "USA", 9, "", "Connecticut", "US", 400000),
    (84009001, "US", "USA", 9001, "Fairfield", "Connecticut", "US", 100000),
    (84090009, "US", "USA", 90009, "Unassigned", "Connecticut", "US", ""),
)
DAYS = ("1/30/20", "1/31/20", "2/29/20", "3/1/20")


def test_the_provinces_of_a_country_are_added_up(tmp_path):
    provider = johns_hopkins.CountryCasesProvider()
    rows = table(
        ("Province/State", "Country/Region", "Lat", "Long", *DAYS),
        ("Hubei", "China", 0, 0, 1, 10, 30, 99),
        ("Hong Kong", "China", 0, 0, 0, 2, 2, 2),
        ("", "Kosovo", 0, 0, 0, 5, 4, 4),
        ("", "Diamond Princess", 0, 0, 0, 700, 700, 700),
        ("", "Antarctica", 0, 0, 0, 11, 11, 11),
    )
    path = archive(tmp_path / "a", {johns_hopkins._PLACES: PLACES, provider.figures: rows})
    figures, problems = summary(provider.read(path))
    iso = "iso-3166-1-alpha-3"
    assert figures == {
        f"{iso}/CHN/2020-01": 1.0, f"{iso}/CHN/2020-02": 2.0, f"{iso}/HKG/2020-01": 1.0,
        f"{iso}/XKX/2020-01": 5.0,
    }  # fmt: skip
    # Cases that the source took back are not a number of cases.
    assert problems == [f"{iso}/XKX/2020-02", f"{iso}/ATA"]


def test_the_cases_of_an_unknown_county_count_in_the_state(tmp_path):
    provider = johns_hopkins.UnitedStatesDeathsProvider()
    rows = table(
        ("UID", "FIPS", "Admin2", "Province_State", "Population", *DAYS),
        (84009001, 9001.0, "Fairfield", "Connecticut", 100000, 0, 3, 5, 5),
        (84090009, 90009.0, "Unassigned", "Connecticut", 0, 0, 1, 7, 7),
        (84088888, 88888.0, "", "Diamond Princess", 0, 0, 1, 7, 7),
    )
    path = archive(tmp_path / "a", {johns_hopkins._PLACES: PLACES, provider.figures: rows})
    assert summary(provider.read(path)) == (
        {
            "us-fips/09/2020-01": 1.0, "us-fips/09/2020-02": 2.0,
            "us-fips/09001/2020-01": 3.0, "us-fips/09001/2020-02": 2.0,
        },
        [],
    )  # fmt: skip


# Robert Koch-Institut


def kreise(*rows):
    head = ("Meldedatum", "Landkreis_id", "Bevoelkerung", "Faelle_gesamt", "Faelle_neu")
    return table(head, *((day, code, people, 0, new) for day, code, people, new in rows))


def test_berlin_is_put_back_together(tmp_path):
    path = tmp_path / "kreise.csv"
    path.write_text(
        kreise(
            ("2020-01-03", "11001", 100000, 1), ("2020-01-03", "11002", 300000, 0),
            ("2020-01-03", "05111", 100000, 2),
            ("2020-01-31", "11001", 100000, 2), ("2020-01-31", "11002", 300000, 5),
            ("2020-01-31", "05111", 100000, 0),
            ("2020-02-01", "11001", 100000, 50),
        )
    )  # fmt: skip
    figures, problems = summary(robert_koch.DivisionCasesProvider().read(path))
    assert figures == {
        "de-ags/11/2020-01": 2.0, "de-ags/11000/2020-01": 2.0,
        "de-ags/05/2020-01": 2.0, "de-ags/05111/2020-01": 2.0,
    }  # fmt: skip
    assert problems == []
    figures, _ = summary(robert_koch.CountryCasesProvider().read(path))
    assert figures == {"iso-3166-1-alpha-3/DEU/2020-01": 2.0}


INFLUENZA = table(
    ("Meldewoche", "Region", "Region_Id", "Altersgruppe", "Fallzahl", "Inzidenz"),
    ("2020-W53", "Deutschland", "00", "00+", 15, 0.02),
    ("2020-W53", "Berlin", "11", "00+", 3, 0.08),
    ("2020-W53", "Berlin", "11", "60+", 3, 0.3),
    ("2021-W01", "Berlin", "11", "00+", 3, "NA"),
    delimiter="\t",
)


def test_the_weeks_of_influenza_start_on_monday(tmp_path):
    path = tmp_path / "influenza.tsv"
    path.write_text(INFLUENZA, encoding="utf-8-sig")
    records = list(robert_koch.DivisionInfluenzaProvider().read(path))
    assert summary(records) == ({"11/2020-W53": 0.08}, ["11/2021-W01"])
    assert records[0].valid == TemporalRange(date(2020, 12, 28), date(2021, 1, 4))
    (country,) = robert_koch.CountryInfluenzaProvider().read(path)
    assert (country.country, country.scheme) == ("DEU", "iso-3166-1-alpha-3")


# Santé publique France


def test_the_months_of_france_are_whole(tmp_path):
    first = date(2020, 5, 13)
    days = [first + timedelta(days=n) for n in range(60)]  # Until 11 July.
    tests = table(
        ("dep", "jour", "pop", "P", "cl_age90"),
        *(
            (dep, day, "100000,00", "1,00", age)
            for dep in ("67", "68")
            for day in days
            for age in (0, 9)
        ),
        delimiter=";",
    )
    hospitals = table(
        ("dep", "date", "reg", "lib_dep", "lib_reg", "dchosp"),
        *(
            (dep, day, "44", dep, "Grand Est", total)
            for dep, totals in (("67", (3, 10)), ("68", (0, 0)))
            for day, total in zip((date(2020, 3, 31), date(2020, 4, 30)), totals, strict=True)
        ),
    )
    path = archive(tmp_path / "a", {"tests.csv": tests, "hospitals.csv": hospitals})
    figures, _ = summary(sante_publique_france.DivisionCasesProvider().read(path))
    assert figures == {
        "insee-departement/67/2020-06": 30.0, "insee-departement/68/2020-06": 30.0,
        "insee-region/44/2020-06": 30.0,
    }  # fmt: skip
    figures, _ = summary(sante_publique_france.DivisionDeathsProvider().read(path))
    assert figures == {
        "insee-departement/67/2020-03": 3.0, "insee-departement/67/2020-04": 7.0,
        "insee-departement/68/2020-03": 0.0, "insee-departement/68/2020-04": 0.0,
        "insee-region/44/2020-03": 1.5, "insee-region/44/2020-04": 3.5,
    }  # fmt: skip


# In the database


@pytest.fixture
def germany(world_loaded):
    territory = Territory.objects.create(label="DEU")
    TerritoryCode.objects.create(
        territory=territory,
        scheme=CodeScheme.objects.create(key="iso-3166-1-alpha-3", name="ISO"),
        code="DEU",
        source="test",
        valid=TemporalRange(PartialDate.day(date(1990, 10, 3)), PartialDate.open()),
    )
    return territory


def test_a_disease_is_shown_without_any_setting(germany, tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    row = {"countryiso3code": "DEU", "date": "2020", "value": 5.4321, "country": {"value": "DEU"}}
    answers = {
        "Influenza": INFLUENZA,
        "worldbank": json.dumps([{"pages": 1, "lastupdated": "2026-12-16"}, [row]]),
    }

    def fake_download(url, path, sha256=""):
        text = next(text for name, text in answers.items() if name in url)
        path.write_text(text)
        return f"{len(text):064x}"

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    call_command("run_pipeline", "rki-influenza", "world-bank-tuberculosis")
    figures = Observation.objects.filter(series__subject__key=str(germany.pk))
    assert set(figures.values_list("series__indicator__code", "value", "status")) == {
        ("influenza-cases", Decimal("0.02"), "reported"),
        ("tuberculosis-incidence", Decimal("5.43"), "estimated"),
    }
    assert set(CoverageRecord.objects.values_list("domain", "valid_from")) == {
        ("influenza-cases", date(2020, 12, 28)),
        ("tuberculosis-incidence", date(2020, 1, 1)),
    }
    official = SourceRule.objects.get(domain="influenza-cases")
    assert (official.subject_key, official.authority) == (str(germany.pk), "official")

    # What an administrator chose stays.
    display = IndicatorDisplay.objects.get(indicator__code="influenza-cases")
    assert (display.is_published, display.keeps_last) == (True, False)
    # A country without influenza is not a gap to fill, unlike one without tuberculosis.
    assert {domain for domain, *_ in _expected()} == {"tuberculosis-incidence"}
    display.is_published = False
    display.save()
    answers["Influenza"] += "\n2021-W02\tDeutschland\t00\t00+\t9\t0.03"
    call_command("run_pipeline", "rki-influenza")
    assert Observation.objects.filter(series__indicator__code="influenza-cases").count() == 2
    display.refresh_from_db()
    assert not display.is_published
