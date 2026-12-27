import csv
import io
import zipfile
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from data_bridge import Rejection
from django_public_works.loading import PlaceRef
from django_temporal_core import TemporalRange

from worldincontext.providers import oeffentliche_vergabe
from worldincontext.providers.oeffentliche_vergabe import OeffentlicheVergabeProvider

NOTICE = {"noticeIdentifier": "n1", "noticeVersion": "01"}
LOT = {**NOTICE, "lotIdentifier": "LOT-0001"}
FURTH = {"placePerformanceCity": "Fürth", "placePerformanceCountrySubdivision": "DE253"}
TOWNS = [
    ("DE253", "09563000", "Fürth"),
    ("DE27A", "09776116", "Lindau (Bodensee)"),
    ("DE27A", "09776111", "Bodolz"),
]


def tables():
    """One awarded lot, in the form of the real files."""
    return {
        "notice": [
            NOTICE
            | {
                "procedureIdentifier": "p1",
                "formType": "result",
                "publicationDate": "2026-11-13T00:00:00+01:00",
            }
        ],
        "purpose": [
            NOTICE | {"lotIdentifier": "", "mainNature": "works", "title": "Neubau Schule"},
            LOT | {"mainNature": "works", "title": "Dach  arbeiten"},
        ],
        "placeOfPerformance": [LOT | FURTH],
        "tender": [LOT | {"tenderValue": "658185.3", "tenderValueCurrency": "EUR"}],
        "duration": [
            LOT
            | {
                "durationStartDate": "2026-05-18T00:00:00+02:00",
                "durationEndDate": "2026-09-11T00:00:00+02:00",
            }
        ],
        "classification": [LOT | {"mainClassificationCode": "45261210"}],
        "contract": [
            NOTICE
            | {
                "winnerDecisionDate": "2026-10-01T00:00:00+02:00",
                "contractConclusionDate": "2025-12-30T00:00:00+01:00",
            }
        ],
        "organisation": [
            NOTICE
            | {
                "organisationName": name,
                "organisationRole": role,
                "organisationNaturalPerson": alone,
            }
            for name, role, alone in (
                ("Stadt Fürth", "buyer", ""),
                ("Erika Mustermann", "buyer", "true"),
                ("Dachdecker Max Mustermann", "winner", "true"),
            )
        ],
        "procedureLotResult": [LOT | {"winnerChosen": "selec-w"}],
    }


@pytest.fixture
def read(tmp_path, monkeypatch):
    """What the provider gives for the tables of one month: no test uses the network."""

    def fake_download(url, path):
        with zipfile.ZipFile(path, "w") as archive:
            for name, rows in read.tables.items():
                text = io.StringIO()
                writer = csv.DictWriter(text, rows[0])
                writer.writeheader()
                writer.writerows(rows)
                archive.writestr(f"{name}.csv", "\ufeff" + text.getvalue())
        return "0" * 64

    monkeypatch.setattr(oeffentliche_vergabe, "download", fake_download)
    monkeypatch.setattr(
        oeffentliche_vergabe,
        "districts",
        lambda path: {code[:5]: (nuts, "") for nuts, code, _ in TOWNS},
    )
    monkeypatch.setattr(
        oeffentliche_vergabe,
        "municipalities",
        lambda path: [(code, name, None, None) for _, code, name in TOWNS],
    )
    monkeypatch.setattr(oeffentliche_vergabe, "_months", lambda today: ["2026-11"])

    def read(tables):
        read.tables = tables
        provider = OeffentlicheVergabeProvider()
        file = tmp_path / "works.json"
        provider.fetch(SimpleNamespace(url="https://example.org"), file)
        read.content = file.read_text()
        return list(provider.read(file))

    return read


def test_an_awarded_lot_has_its_price_place_and_dates(read):
    (fact,) = read(tables())
    work = fact.payload
    assert fact.key == "p1/LOT-0001"
    assert work.title == "Neubau Schule – Dach arbeiten"
    assert work.place == PlaceRef(scheme="ags", code="09563000", level="municipality")
    assert work.valid == TemporalRange(date(2026, 5, 18), date(2026, 9, 12))
    assert (work.owner_name, work.category_code) == ("Stadt Fürth", "45261210")
    (amount,) = work.amounts
    assert (amount.kind, str(amount.value), amount.with_tax) == ("contract", "658185.30", None)


def test_no_person_is_kept_even_in_the_file(read):
    read(tables())
    assert "Stadt Fürth" in read.content
    assert "Mustermann" not in read.content


@pytest.mark.parametrize("value", ["", "0", "0.01", "1"])
def test_a_price_that_is_not_published_is_missing(read, value):
    source = tables()
    source["tender"][0]["tenderValue"] = value
    (fact,) = read(source)
    assert fact.payload.amounts == ()


def test_several_offers_for_a_lot_give_no_price(read):
    source = tables()
    source["tender"] *= 2
    (fact,) = read(source)
    assert fact.payload.amounts == ()


@pytest.mark.parametrize(
    ("city", "region", "expected"),
    [
        # A city that is its own district, however it is written.
        ("Fürth, Rathaus", "DE253", ("ags", "09563000")),
        ("Lindau", "DE27A", ("ags", "09776116")),
        ("LINDAU (Bodensee)", "DE27A", ("ags", "09776116")),
        ("Lindao", "DE27A", ("nuts", "DE27A")),
        ("", "DE27A", ("nuts", "DE27A")),
        ("Wien", "AT130", None),
    ],
)
def test_a_town_is_found_or_left_out(read, city, region, expected):
    source = tables()
    source["placeOfPerformance"][0] |= {
        "placePerformanceCity": city,
        "placePerformanceCountrySubdivision": region,
    }
    (fact,) = read(source)
    place = fact.payload.place
    assert (place and (place.scheme, place.code)) == expected


def test_without_dates_the_year_is_the_one_of_the_contract(read):
    source = tables()
    source["duration"][0]["durationEndDate"] = "2999-12-31T00:00:00+01:00"
    (fact,) = read(source)
    assert fact.payload.valid == TemporalRange.whole_year(2025)


def test_only_awarded_works_are_read(read):
    source = tables()
    source["procedureLotResult"][0]["winnerChosen"] = "clos-nw"
    assert read(source) == []
    source = tables()
    source["purpose"][1]["mainNature"] = "supplies"
    assert read(source) == []
    source = tables()
    source["notice"][0]["formType"] = "cont-modif"
    assert read(source) == []


def test_a_later_notice_replaces_the_former_one(read):
    source = tables()
    for rows in source.values():
        rows += [row | {"noticeIdentifier": "n2"} for row in rows]
    source["notice"][1]["publicationDate"] = "2026-11-20T00:00:00+01:00"
    source["tender"][1]["tenderValue"] = "700000"
    (fact,) = read(source)
    assert fact.payload.reference == "n2-01"
    assert str(fact.payload.amounts[0].value) == "700000.00"


def test_works_with_an_unreadable_price_are_set_aside(read):
    source = tables()
    source["tender"][0]["tenderValue"] = "'-76021"
    (rejection,) = read(source)
    assert isinstance(rejection, Rejection)


def test_works_without_a_title_are_set_aside(read):
    source = tables()
    for row in source["purpose"]:
        row["title"] = " "
    (rejection,) = read(source)
    assert isinstance(rejection, Rejection)


def test_the_months_go_on_until_today():
    months = list(oeffentliche_vergabe._months(date(2024, 2, 1)))
    assert (months[0], months[1], months[-1], len(months)) == ("2022-12", "2023-01", "2024-02", 15)


def test_the_places_of_germany_are_named_by_their_register(monkeypatch):
    from worldincontext.providers import bkg_places

    monkeypatch.setattr(
        bkg_places,
        "districts",
        lambda path: {"06435": ("DE719", "Main-Kinzig-Kreis"), "06415": ("DE719", "Hanau")},
    )
    monkeypatch.setattr(
        bkg_places,
        "municipalities",
        lambda path: [("06415000", "Hanau", Decimal("8.9"), Decimal("50.1"))],
    )
    district, town = (fact.payload for fact in bkg_places.BkgPlacesProvider().read(None))
    assert (district.code, district.name) == ("DE719", "Hanau, Main-Kinzig-Kreis")
    assert district.latitude is None
    assert (town.scheme, town.name, town.latitude) == ("ags", "Hanau", Decimal("50.1"))
