import csv
import io
import zipfile
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from data_bridge import Rejection
from django_temporal_core import TemporalRange
from django_temporal_core.places import PlaceRef

from worldincontext.providers import census_places, files, usaspending
from worldincontext.providers.usaspending import UsaSpendingProvider

ROW = {
    "cfda_number": "20.205",
    "business_types_code": "A",
    "assistance_award_unique_key": "award",
    "action_date": "2025-07-16",
    "action_type_code": "A1",
    "prime_award_transaction_place_of_performance_state_fips_code": "27",
    "prime_award_transaction_place_of_performance_county_fips_code": "27129",
    "prime_award_base_transaction_description": (
        "PROJECT TITLE: CSAH 4 :::: PROJECT DESCRIPTION: CONSTRUCT A  ROUNDABOUT"
    ),
    "total_obligated_amount": "40304.80",
    "total_non_federal_funding_amount": "46017.20",
    "recipient_name": "MINNESOTA DEPARTMENT OF TRANSPORTATION",
    "recipient_uei": "JL4EX4R4A647",
    "award_id_fain": "693JJ2",
    "period_of_performance_start_date": "",
    "period_of_performance_current_end_date": "2032-07-08",
}


@pytest.fixture
def read(tmp_path, monkeypatch):
    """What the provider gives for these lines: no test uses the network."""

    def fake_download(url, path):
        with zipfile.ZipFile(path, "w") as archive:
            text = io.StringIO()
            writer = csv.DictWriter(text, ROW)
            writer.writeheader()
            writer.writerows(read.rows)
            archive.writestr("file.csv", text.getvalue())

    monkeypatch.setattr(usaspending, "download", fake_download)
    monkeypatch.setattr(usaspending, "_archives", lambda url, today: ["https://example.org"])

    def read(*rows):
        read.rows = [ROW | row for row in rows]
        provider, file = UsaSpendingProvider(), tmp_path / "works.json"
        provider.fetch(SimpleNamespace(url="https://example.org"), file)
        return list(provider.read(file))

    return read


def test_road_works_have_their_funding_and_county(read):
    (fact,) = read({})
    work = fact.payload
    assert work.title == "CSAH 4 – CONSTRUCT A ROUNDABOUT"
    assert work.place == PlaceRef(scheme="fips-county", code="27129", level="county")
    assert work.valid == TemporalRange.whole_year(2025)
    assert [(amount.kind, amount.value) for amount in work.amounts] == [
        ("funding", Decimal("86322.00")),
        ("grant", Decimal("40304.80")),
    ]


def test_the_last_state_of_an_award_wins_and_its_year_stays(read):
    later = {"action_date": "2026-03-01", "action_type_code": "EX"}
    (fact,) = read(later | {"total_obligated_amount": "50000"}, {})
    assert fact.payload.amounts[1].value == Decimal("50000")
    assert fact.payload.valid == TemporalRange.whole_year(2025)
    assert fact.payload.published_on == date(2026, 3, 1)


@pytest.mark.parametrize(
    "row",
    [
        {"cfda_number": "20.106"},
        {"business_types_code": "P"},
        # Awarded before the first file: its year is not known.
        {"action_type_code": "EX"},
    ],
)
def test_other_lines_are_left_out(read, row):
    assert read(row) == []


def test_what_the_source_does_not_say_stays_missing(read):
    county = "prime_award_transaction_place_of_performance_county_fips_code"
    amounts = {"total_obligated_amount": "-5", "total_non_federal_funding_amount": ""}
    (fact,) = read({county: ""} | amounts)
    assert fact.payload.place == PlaceRef(scheme="fips-state", code="27", level="state")
    assert fact.payload.amounts == ()
    (rejection,) = read({"total_obligated_amount": "n/a"})
    assert isinstance(rejection, Rejection)


def test_the_dates_of_the_works_are_used_when_both_are_known(read):
    (fact,) = read({"period_of_performance_start_date": "2024-09-18"})
    assert fact.payload.valid == TemporalRange(date(2024, 9, 18), date(2032, 7, 8))


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("PROJECT TITLE: Bridge :::: PROJECT DESCRIPTION:", "Bridge"),
        (
            "PROJECT TITLE: Bridge :::: PROJECT DESCRIPTION: New bridge on I-40",
            "New bridge on I-40",
        ),
        ("PROJECT TITLE: New bridge :::: PROJECT DESCRIPTION: Bridge", "New bridge"),
        ("Resurface a road", "Resurface a road"),
        ("", ""),
    ],
)
def test_the_labels_of_the_source_are_not_in_the_title(text, title):
    assert usaspending._title(text) == title


def test_each_fiscal_year_has_one_archive(monkeypatch):
    def fake_post(url, json, timeout):
        year = json["fiscal_year"]
        listed = [{"fiscal_year": None, "url": "delta"}]
        if year < 2020:
            listed.append({"fiscal_year": year, "url": str(year)})
        return SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: {"monthly_files": listed}
        )

    monkeypatch.setattr(usaspending.requests, "post", fake_post)
    assert list(usaspending._archives("https://example.org", date(2019, 10, 1))) == ["2018", "2019"]


def test_the_counties_have_a_point_and_former_ones_stay(tmp_path, monkeypatch):
    header = "USPS|GEOID|NAME|INTPTLAT|INTPTLONG"
    editions = {
        "2025": [header, "CT|09110|Capitol Planning Region|41.8|-72.6"],
        "2021": [header, "CT|09110|Old name|1|1", "CT|09003|Hartford County|41.8|-72.7   "],
    }

    def fake_download(url, path):
        lines = "\n".join(editions[url.split("/")[-1][:4]])
        if "2021" in url:
            lines = lines.replace("|", "\t")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("counties.txt", lines)

    monkeypatch.setattr(files, "download", fake_download)
    provider, file = census_places.CensusPlacesProvider(), tmp_path / "places.zip"
    provider.fetch(None, file)
    found = {fact.payload.code: fact.payload for fact in provider.read(file)}
    assert {code: place.name for code, place in found.items()} == {
        "09110": "Capitol Planning Region, CT",
        "09003": "Hartford County, CT",
    }
    assert found["09003"].longitude == Decimal("-72.7")
