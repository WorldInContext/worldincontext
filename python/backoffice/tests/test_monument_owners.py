"""Who owns and runs the monuments, from answers with the form of the real ones."""

import json

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_heritage.models import Site
from django_links.models import Link
from django_temporal_core import PartialDate, TemporalRange
from museum.data import load_sites

from worldincontext.economy.companies.pipelines import WikidataCompanies
from worldincontext.links import topics
from worldincontext.progress.collect import World
from worldincontext.providers.french_monuments import NationalMonumentManagerProvider
from worldincontext.providers.wikidata_monument_owners import WikidataMonumentOwnersProvider

NORMAL = "http://wikiba.se/ontology#NormalRank"
LABELS = {
    "Q7": "château d'Exemple",
    "Q8": "musée d'Exemple",
    "Q20": "Exploitation SA",
    "Q21": "Ville d'Exemple",
    "Q22": "Ann Demo",
    "Q23": "famille Demo",
    "Q24": "Bâtisseurs réunis",
}
CLASSES = {"Q20": "Q1000", "Q21": "Q2000", "Q22": "Q5", "Q23": "Q3000", "Q24": "Q1000"}
#: The classes under each root.
UNDER = {
    "Q43229": {"Q1000", "Q3000"},
    "Q56061": {"Q2000"},
    "Q8436": {"Q3000"},
    "Q4830453": {"Q1000"},
}


def said(item, property_, owner, **more):
    return {"item": item, "property": property_, "owner": owner, "rank": NORMAL, **more}


SAID = [
    said("Q7", "P127", "Q21"),
    said("Q7", "P127", "Q22"),
    said("Q7", "P127", "Q23"),
    said("Q7", "P137", "Q20", start="2005-01-01T00:00:00Z", startPrecision="11"),
    said("Q7", "P193", "Q24"),
    said("Q8", "P137", "Q20"),
]


def ask(self, session, query):
    def asked(items):
        return [item for item in items if f"wd:{item} " in query]

    if "wdt:P539" in query:
        return [{"item": "Q8", "code": "M1"}, {"item": "Q9", "code": "M2"}]
    if "P859" in query:
        return [row for row in SAID if f"wd:{row['item']} " in query]
    if "?root" in query:
        roots = asked(UNDER)
        return [
            {"class": one}
            for one in asked(set(CLASSES.values()))
            if any(one in UNDER[root] for root in roots)
        ]
    if "wdt:P31 wd:Q5" in query:
        return [{"item": item} for item in asked(CLASSES) if CLASSES[item] == "Q5"]
    if "wdt:P31 ?class" in query:
        return [{"item": item, "class": CLASSES[item]} for item in asked(CLASSES)]
    if "wdt:P298" in query:
        return []
    return [
        {"item": "Q7", "property": "P571", "time": "1900-01-01T00:00:00Z", "precision": "9"},
        {"item": "Q24", "property": "P576", "time": "1920-01-01T00:00:00Z", "precision": "9"},
    ]


@pytest.fixture
def wikidata(monkeypatch):
    provider = WikidataMonumentOwnersProvider
    monkeypatch.setattr(provider, "_ask", ask)
    monkeypatch.setattr(
        provider, "_labels", lambda self, session, items: {one: LABELS[one] for one in items}
    )


@pytest.fixture
def castle(world_loaded, wikidata):
    load_sites()
    Site.objects.get(code="M1").correct(url="https://www.wikidata.org/wiki/Q7")
    call_command("run_pipeline", "wikidata-monument-owners")


def test_only_organizations_own_a_monument(castle):
    found = {
        (link.kind.code, link.origin.label): str(link.valid)
        for link in Link.objects.current().select_related("kind", "origin")
    }
    assert found.keys() == {
        ("owns-monument", "Ville d'Exemple"),
        ("runs-monument", "Exploitation SA"),
        ("built-monument", "Bâtisseurs réunis"),
    }
    assert found["runs-monument", "Exploitation SA"] == "[2005-01-01, ..)"
    # Even if the builder has closed since.
    assert found["built-monument", "Bâtisseurs réunis"] == "[1900, ..)"


def test_their_companies_are_loaded_too(castle, monkeypatch, tmp_path):
    asked = {}
    monkeypatch.setattr(WikidataCompanies.provider, "fetch", lambda *a, **more: asked.update(more))
    WikidataCompanies().fetch(None, tmp_path / "companies")
    # Not the city.
    assert asked["items"] == {"Q20", "Q24"}


def test_they_are_not_a_subject_of_the_links_between_countries(castle):
    assert not list(topics.collect(World()))


def test_a_museum_is_known_by_its_number(wikidata, tmp_path):
    provider = WikidataMonumentOwnersProvider()
    provider.fetch(None, tmp_path / "file", museums=["M1"])
    [link] = provider.read(tmp_path / "file")
    assert (link.destination.scheme, link.destination.code) == ("monument", "M1")


def test_the_ministry_says_who_runs_its_monuments(wikidata, tmp_path, monkeypatch):
    path = tmp_path / "visits.csv"
    path.write_text(
        "Nom de l'établissement;Année;Libellé géographique commune;Total\n"
        "Abbaye de Cluny;2023;Cluny;10\nAbbaye de Cluny;2024;Cluny;20\nAutre;2024;Ici;5\n"
    )
    [link] = NationalMonumentManagerProvider().read(path)
    assert (link.origin.label, link.destination.code) == (
        "Centre des monuments nationaux",
        "Q220301",
    )
    assert link.valid == TemporalRange(PartialDate.unknown(), PartialDate.open())
    # Wikidata does not repeat it.
    content = {
        "places": {"Q220301": ["Q220301"]},
        "said": [said("Q220301", "P137", "Q20"), said("Q220301", "P127", "Q20")],
        "labels": {"Q220301": "abbaye de Cluny", "Q20": "Exploitation SA"},
        "persons": [], "media": {}, "codes": {}, "lives": {},
    }  # fmt: skip
    path.write_text(json.dumps(content))
    found = list(WikidataMonumentOwnersProvider().read(path))
    assert not [one for one in found if isinstance(one, Rejection)]
    assert [one.kind for one in found] == ["owns-monument"]
