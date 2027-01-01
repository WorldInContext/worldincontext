"""The Wikidata items of the towns and regions, from answers with the form of the real ones."""

from datetime import date

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders import items as borders_items
from worldincontext.providers.wikidata_items import WikidataItemsProvider

OPEN = PartialDate.open()
ANSWERS = {
    "P374": [("Q90", "75056"), ("Q1", "35184"), ("Q2", "35184"), ("Q3", "99999"), ("Q4", "750")],
    "P2586": [("Q12820", "78"), ("Q90", "75"), ("Q17054", "972")],
    "P2585": [("Q17054", "02")],
    # Berlin is a Land, a Kreis and a Gemeinde.
    "P439": [("Q64", "11000000")],
    "P440": [("Q64", "11000")],
    "P1388": [("Q64", "110000000000")],
}


@pytest.fixture
def places(world_loaded, monkeypatch, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    asked = []

    def ask(self, session, query):
        property_ = query.partition("p:")[2].partition(" ")[0]
        asked.append(property_)
        return [{"place": item, "code": code} for item, code in ANSWERS[property_]]

    monkeypatch.setattr(WikidataItemsProvider, "_ask", ask)
    for label, scheme, code, start, end in (
        ("Paris", "insee-commune", "75056", date(1943, 1, 1), OPEN),
        ("Montauban", "insee-commune", "35184", date(1943, 1, 1), OPEN),
        ("Seine-et-Oise", "insee-departement", "78", date(1943, 1, 1), date(1968, 1, 1)),
        ("Paris, department", "insee-departement", "75", date(1968, 1, 1), OPEN),
        ("Martinique", "insee-departement", "972", date(1947, 1, 1), OPEN),
        ("Martinique, region", "insee-region", "02", date(1982, 1, 1), OPEN),
        ("Berlin, town", "de-ags", "11000000", date(1990, 10, 3), OPEN),
        ("Berlin, district", "de-ags", "11000", date(1990, 10, 3), OPEN),
        ("Berlin", "de-ags", "11", date(1990, 10, 3), OPEN),
        ("Yvelines", "insee-departement", "78", date(1968, 1, 1), OPEN),
    ):
        TerritoryCode.objects.create(
            territory=Territory.objects.create(label=label),
            scheme=CodeScheme.objects.get_or_create(key=scheme, defaults={"name": scheme})[0],
            code=code,
            valid=TemporalRange(start, end),
            source="test",
        )
    return asked


def items():
    found = TerritoryCode.objects.current().filter(scheme__key__startswith="wikidata-")
    return {code.territory.label: (code.code, str(code.valid)) for code in found}


def test_a_place_has_the_item_of_its_code(places):
    call_command("run_pipeline", "wikidata-items")
    assert items() == {
        "Paris": ("Q90", "[1943-01-01, ..)"),
        # Not the department that had this code before.
        "Yvelines": ("Q12820", "[1968-01-01, ..)"),
        # One item can be of several levels.
        "Paris, department": ("Q90", "[1968-01-01, ..)"),
        "Martinique": ("Q17054", "[1947-01-01, ..)"),
        "Martinique, region": ("Q17054", "[1982-01-01, ..)"),
        "Berlin": ("Q64", "[1990-10-03, ..)"),
        "Berlin, district": ("Q64", "[1990-10-03, ..)"),
        "Berlin, town": ("Q64", "[1990-10-03, ..)"),
    }
    # Only the countries that are on the map are asked for.
    assert places == ["P374", "P2586", "P2585", "P439", "P440", "P1388"]
    # Nothing says which of the two items is right.
    issue = Issue.objects.get(run__pipeline__code="wikidata-items")
    assert "Q1, Q2" in issue.reason


def test_the_items_of_the_countries_are_left_alone(places):
    call_command("run_pipeline", "wikidata-items")
    assert not TerritoryCode.objects.filter(scheme__key="wikidata").exists()


def test_a_new_import_moves_the_items_to_the_scheme_of_their_level(places, monkeypatch):
    with monkeypatch.context() as before:
        before.setattr(borders_items, "_SCHEMES", {})
        before.setattr(borders_items.WikidataItems, "revision", 1)
        before.setattr(borders_items.WikidataItems, "max_set_aside_share", 1)
        call_command("run_pipeline", "wikidata-items")
    assert len(items()) < 8
    call_command("run_pipeline", "wikidata-items")
    assert len(items()) == 8
    berlin = TerritoryCode.objects.current().filter(code="Q64")
    levels = berlin.values_list("scheme__key", flat=True)
    assert sorted(levels) == ["wikidata-division", "wikidata-place", "wikidata-region"]
