import re

import pytest
from django.core.management import call_command
from django_biographies.models import Creation
from django_temporal_core.models import Source

from worldincontext.providers.wikidata_creations import WikidataCreationsProvider

DAY = "T00:00:00Z"
JULIAN, GREGORIAN = "Q1985786", "Q1985727"
AUTHORS = {
    "P57": [("Q1", "Q51")],
    "P86": [("Q1", "Q52"), ("Q2", "Q52")],
    "P170": [("Q3", "Q53"), ("Q3", "Q57"), ("Q8", "Q53"), ("Q9", "Q53")],
    "P50": [("Q4", "Q54")],
    "P84": [("Q5", "http://www.wikidata.org/.well-known/genid/unknown")],
    "P61": [("Q6", "Q55"), ("Q6", "Q56")],
}
CLAIMS = [
    # A film is also an artwork there.
    ("Q1", "P31", "Q101"), ("Q1", "P495", "Q90"),
    ("Q2", "P31", "Q102"),
    ("Q3", "P31", "Q103"), ("Q3", "P276", "Q91"), ("Q3", "P195", "Q93"),
    ("Q3", "P495", "Q90"), ("Q3", "P135", "Q80"),
    ("Q4", "P31", "Q104"),
    ("Q5", "P31", "Q105"), ("Q5", "P625", "Point(2.29 48.85)"), ("Q5", "P131", "Q90"),
    # A website is a written work there.
    ("Q8", "P31", "Q108"),
    # An imaginary person has a creator too, but is not a work.
    ("Q9", "P31", "Q109"),
]  # fmt: skip
DATES = [
    ("Q1", "1960-01-01", "9", GREGORIAN), ("Q1", "1959-05-04", "11", GREGORIAN),
    # Less than the day says.
    ("Q1", "1950-01-01", "8", GREGORIAN),
    ("Q3", "1503-01-01", "9", JULIAN), ("Q4", "-0750-01-01", "7", JULIAN),
    ("Q6", "1898-12-21", "11", GREGORIAN),
]  # fmt: skip
ROOTS = [
    ("Q101", "Q11424"), ("Q101", "Q4502142"), ("Q102", "Q2188189"), ("Q103", "Q4502142"),
    ("Q104", "Q7725634"), ("Q105", "Q811979"),
    ("Q108", "Q47461344"), ("Q108", "Q35127"),
]  # fmt: skip
LABELS = {
    "Q1": "un film", "Q2": "Symphonie", "Q3": "Portrait", "Q4": "Épopée", "Q5": "Tour",
    "Q6": "radium", "Q51": "Une cinéaste", "Q52": "Un compositeur", "Q53": "Un peintre",
    "Q54": "Un poète", "Q55": "Une chimiste", "Q56": "Un physicien", "Q80": "Renaissance",
    "Q57": "Un héros", "Q8": "Un site", "Q90": "Paris", "Q91": "salle 711",
    "Q92": "une aile", "Q93": "des tableaux", "Q94": "un musée",
}  # fmt: skip


def answer(self, session, query):
    def rows(names, values):
        return [dict(zip(names.split(), value, strict=True)) for value in values]

    if "wikibase:sitelinks ?pages" in query:
        name = re.search(r"wdt:(P\d+) \?author", query)[1]
        return rows("item pages author", [(a, "60", b) for a, b in AUTHORS.get(name, ())])
    if "psv:P571" in query:
        dated = [(a, b + DAY, c, d) for a, b, c, d in DATES]
        return rows("item time precision calendar", dated)
    if "schema:description" in query:
        return rows("item text", [("Q3", "tableau")])
    if "wd:Q95074" in query:
        return rows("item", [("Q57",)])
    if "?museum" in query:
        return rows("museum", [("Q94",)])
    if "?whole" in query:
        # The room does not say where it is, but the collection does.
        return rows("item whole", [("Q91", "Q91"), ("Q93", "Q93"), ("Q93", "Q94")])
    if "P279*" in query:
        return rows("item root", ROOTS)
    if "'P31'" in query:
        return rows("item property value", CLAIMS)
    if "wdt:P361" in query:
        # A room has no point of its own.
        return rows("item part point", [("Q91", "Q92", "Point(2.33 48.86)")])
    assert "wdt:P625 ?point" in query
    return rows("item point", [("Q90", "Point(2.35 48.85)")])


@pytest.fixture
def creations(monkeypatch, settings, tmp_path, db):
    settings.MEDIA_ROOT = tmp_path / "media"
    monkeypatch.setattr(WikidataCreationsProvider, "_ask", answer)
    monkeypatch.setattr(
        WikidataCreationsProvider,
        "_labels",
        lambda self, session, items: {item: LABELS[item] for item in items if item in LABELS},
    )
    call_command("run_pipeline", "wikidata-creations")
    return {creation.code: creation for creation in Creation.objects.current()}


def test_creations_have_their_domain_and_their_authors(creations):
    assert {
        code: (one.domain, [author["name"] for author in one.authors])
        for code, one in creations.items()
    } == {
        # Its composer did not make the film.
        "Q1": ("stage", ["Une cinéaste"]),
        "Q2": ("music", ["Un compositeur"]),
        "Q3": ("arts", ["Un peintre"]),
        "Q4": ("letters", ["Un poète"]),
        # Nobody knows who.
        "Q5": ("arts", []),
        "Q6": ("sciences", ["Une chimiste", "Un physicien"]),
    }
    portrait = creations["Q3"]
    assert (portrait.name, portrait.description, portrait.movement) == (
        "Portrait", "tableau", "Renaissance",
    )  # fmt: skip
    assert Source.objects.get(code="wikidata-creations").license == "CC0 1.0"


def test_creations_say_when_and_where(creations):
    assert {code: (one.made, one.place_kind, one.location) for code, one in creations.items()} == {
        "Q1": ("1959", "country", "Paris"),
        "Q2": ("", "", ""),
        "Q3": ("1503", "kept", "salle 711, un musée"),
        "Q4": ("VIIIe siècle av. J.-C.", "", ""),
        "Q5": ("", "site", "Paris"),
        "Q6": ("1898", "", ""),
    }
    assert creations["Q2"].valid_from_precision == "unknown"
    # It was there on the first day of the map.
    assert creations["Q4"].valid_from_precision == "open"
    assert float(creations["Q3"].longitude) == 2.33
