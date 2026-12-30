"""Links between countries, from answers with the form of the real ones."""

import hashlib
import json
from datetime import date

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_links.models import Kind, Link
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers import world_bank_aid
from worldincontext.providers.files import write_archive
from worldincontext.providers.wikidata_memberships import WikidataMembershipsProvider


@pytest.fixture
def places(world_loaded):
    schemes = {
        key: CodeScheme.objects.create(key=key, name=key)
        for key in ("wikidata", "iso-3166-1-alpha-3")
    }

    def add(label, scheme, code):
        territory = Territory.objects.create(label=label)
        TerritoryCode.objects.create(
            territory=territory,
            scheme=schemes[scheme],
            code=code,
            valid=TemporalRange(date(1900, 1, 1), PartialDate.open()),
            source="test",
        )

    add("France", "iso-3166-1-alpha-3", "FRA")
    add("Mali", "iso-3166-1-alpha-3", "MLI")
    add("Allemagne", "iso-3166-1-alpha-3", "DEU")
    add("RDA", "wikidata", "Q16957")


def links():
    """Every current link: its ends, its period and its value."""
    found = Link.objects.current().select_related("origin", "destination")
    return sorted(
        (link.origin.label, link.destination.label, str(link.valid), link.value) for link in found
    )


def reasons():
    return " ".join(Issue.objects.values_list("reason", flat=True))


# --- Alliances and organizations -----------------------------------------------------------


def member(item, country, start=None, end=None):
    row = {"item": item, "country": country, "statement": f"{item}-{country}-{start}"}
    if start:
        row |= {"start": f"{start}T00:00:00Z", "startPrecision": "11"}
    if end:
        row |= {"end": f"{end}T00:00:00Z", "endPrecision": "11"}
    return row


MEMBERS = [
    member("Q7184", "Q142", "1949-04-04"),
    # The same one again, without its date.
    member("Q7184", "Q142"),
    member("Q7184", "Q183", "1955-05-06"),
    member("Q41644", "Q16957", "1955-05-14", "1990-09-24"),
    member("Q1065", "Q142"),
    member("Q1065", "Q99", "1960-01-01"),
]
LIVES = [
    {"item": item, "property": property_, "time": f"{day}T00:00:00Z", "precision": "11"}
    for item, property_, day in (
        ("Q7184", "P571", "1949-04-04"),
        ("Q41644", "P571", "1955-05-14"),
        ("Q41644", "P576", "1991-07-01"),
        ("Q1065", "P571", "1945-10-24"),
    )
]
CODES = {"Q142": "FRA", "Q183": "DEU", "Q16957": "DDR", "Q99": "ZZZ"}
LABELS = {"Q7184": "OTAN", "Q41644": "Pacte de Varsovie", "Q1065": "ONU"}


@pytest.fixture
def wikidata(monkeypatch):
    def ask(self, session, query):
        if "wdt:P298" in query:
            return [{"item": item, "code": code} for item, code in CODES.items()]
        return MEMBERS if "P463" in query else LIVES

    monkeypatch.setattr(WikidataMembershipsProvider, "_ask", ask)
    monkeypatch.setattr(
        WikidataMembershipsProvider,
        "_labels",
        lambda self, session, items: {item: LABELS.get(item, item) for item in items},
    )


def test_the_members_of_an_alliance_have_their_dates(places, wikidata):
    call_command("run_pipeline", "wikidata-memberships")
    known = links()
    assert ("Allemagne", "OTAN", "[1955-05-06, ..)", None) in known
    # The ISO code of a former country is no longer used: it is known by its item.
    assert [link[:2] for link in known if link[0] == "RDA"] == [("RDA", "Pacte de Varsovie")]
    # Once, with its date.
    assert [link[2] for link in known if link[:2] == ("France", "OTAN")] == ["[1949-04-04, ..)"]
    assert "ZZZ" in reasons()


def test_a_member_without_a_date_is_not_certain(places, wikidata):
    call_command("run_pipeline", "wikidata-memberships")
    link = Link.objects.current().get(destination__label="ONU", origin__label="France")
    assert link.valid.start.earliest == date(1945, 10, 24)
    assert link.valid.start.latest > date(2025, 1, 1)


def test_the_words_of_an_administrator_stay(places, wikidata):
    call_command("run_pipeline", "wikidata-memberships")
    Kind.objects.filter(code="military-alliance").update(name="Pactes")
    call_command("run_pipeline", "wikidata-memberships")
    assert Kind.objects.get(code="military-alliance").name == "Pactes"


# --- Aid -----------------------------------------------------------------------------------


def page(rows, **more):
    return json.dumps([{"pages": 1, "lastupdated": "2026-12-16", **more}, rows])


def given(code, year, value):
    return {"countryiso3code": code, "date": str(year), "value": value, "country": {"value": code}}


@pytest.fixture
def world_bank(monkeypatch):
    regions = {"MLI": "Sub-Saharan Africa", "DEU": "Europe", "SSF": "Aggregates"}
    answers = {
        "FRA": [
            given("MLI", 2023, 20055526.7333984),
            given("MLI", 2022, -4000000),
            given("MLI", 2021, None),
            given("SSF", 2023, 5000000000),
            given("", 2023, 7000000000),
        ],
        "CEC": [given("MLI", 2023, 90000000)],
    }

    def download_all(urls, path, **options):
        contents = {name: page(answers.get(name.removesuffix(".json"), [])) for name in urls}
        contents["countries.json"] = page(
            [{"id": code, "region": {"value": region}} for code, region in regions.items()]
        )
        write_archive(contents, path)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    monkeypatch.setattr(world_bank_aid, "download_all", download_all)
    return answers


def test_aid_goes_from_a_donor_to_a_country(places, world_bank):
    call_command("run_pipeline", "world-bank-aid")
    assert links() == [
        # More was paid back than given.
        ("France", "Mali", "[2022-01-01, 2023-01-01)", -4000000),
        ("France", "Mali", "[2023-01-01, 2024-01-01)", 20055527),
        ("Union européenne", "Mali", "[2023-01-01, 2024-01-01)", 90000000),
    ]
    # Groups of countries are not an error.
    assert not Issue.objects.exists()


def test_an_aid_that_is_corrected_keeps_its_former_value(places, world_bank):
    call_command("run_pipeline", "world-bank-aid")
    world_bank["CEC"][0]["value"] = 95000000
    call_command("run_pipeline", "world-bank-aid")
    values = Link.objects.filter(origin__label="Union européenne").order_by("known_from")
    assert list(values.values_list("value", flat=True)) == [90000000, 95000000]
    assert values.current().get().value == 95000000
