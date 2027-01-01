"""The known people and the steps of their lives, from small answers of Wikidata."""

from datetime import date

import pytest
from django.core.management import call_command
from django_biographies.models import Domain, Person, Step
from django_data_bridge.models import Issue
from django_data_coverage.models import SourceRule
from django_temporal_core.models import Source

from worldincontext.providers import wikidata_people
from worldincontext.providers.wikidata_people import WikidataPeopleProvider

DAY = "T00:00:00Z"
DATES = [
    ("Q1", "P569", "1867-11-07", "11"), ("Q1", "P570", "1934-07-04", "11"),
    ("Q2", "P569", "1889-01-01", "9"), ("Q2", "P570", "1945-04-30", "11"),
    ("Q3", "P569", "1970-01-01", "9"),
    # Nobody knows when he died.
    ("Q4", "P569", "1452-04-24", "11"),
    ("Q5", "P569", "-0383-01-01", "9"), ("Q5", "P570", "-0321-01-01", "9"),
    # Born before the year 1, and dead after it.
    ("Q6", "P569", "-0003-01-01", "9"), ("Q6", "P570", "0065-01-01", "9"),
]  # fmt: skip
CLAIMS = [
    ("Q1", "P106", "Q100"), ("Q1", "P19", "Q270"), ("Q1", "P20", "Q90"),
    ("Q2", "P106", "Q101"), ("Q2", "P106", "Q102"),
    ("Q3", "P106", "Q103"),
    ("Q4", "P106", "Q100"), ("Q4", "P106", "Q101"),
]  # fmt: skip
TEXTS = [
    ("Q1", "en", "Polish-French physicist (1867–1934)"), ("Q1", "fr", "physicienne"),
    ("Q2", "en", "Dictator of Germany"),
    ("Q3", "en", "American actress"),
    ("Q4", "en", "Italian polymath"),
]  # fmt: skip
STEPS = [
    ("Q1", "S1", "P69", "Q200"), ("Q1", "S2", "P108", "Q201"), ("Q1", "S3", "P937", "Q90"),
    ("Q1", "S4", "P551", "Q270"), ("Q1", "S5", "P166", "Q300"), ("Q1", "S6", "P166", "Q301"),
    ("Q3", "S7", "P551", "Q90"),
]  # fmt: skip
STEP_DATES = [
    ("S1", "P580", "1891"), ("S1", "P582", "1893"),
    ("S2", "P580", "1906"), ("S3", "P580", "1906"), ("S5", "P585", "1903"),
]  # fmt: skip
LABELS = {
    "Q1": "Marie Curie", "Q2": "Adolf Hitler", "Q3": "Une actrice", "Q4": "Un polymathe",
    "Q5": "Aristote", "Q6": "Sénèque", "Q90": "Paris", "Q270": "Varsovie",
    "Q200": "université de Paris", "Q201": "laboratoire", "Q300": "prix Nobel de physique",
    "Q301": "médaille inconnue", "Q400": "doctorat",
}  # fmt: skip
ROOTS = {"Q100": "Q901", "Q101": "Q3391743", "Q102": "Q36180", "Q103": "Q33999"}
NAMES = {"Q100": ["physicist"], "Q101": ["painter"], "Q102": ["writer"],
         "Q103": ["actor", "actress"]}  # fmt: skip


def answer(self, session, query):
    def rows(names, values):
        return [dict(zip(names.split(), value, strict=True)) for value in values]

    if "wikibase:sitelinks ?pages ." in query:
        assert f">= {wikidata_people.PAGES}" in query
        return rows("item pages", [(f"Q{number}", str(300 - number)) for number in range(1, 7)])
    if "psv:P569" in query:
        return rows(
            "item property time precision calendar",
            [(a, b, c + DAY, d, "Q1985786" if c < "1582" else "Q1985727") for a, b, c, d in DATES],
        )
    if "p:P570 []" in query:
        return rows("item", [("Q1",), ("Q2",), ("Q4",), ("Q5",), ("Q6",)])
    if "schema:description" in query:
        return rows("item language text", TEXTS)
    if "wdt:P106" in query:
        return rows("item property value", CLAIMS)
    if "pqv:P580" in query:
        dated = [(s, name, f"{year}-01-01{DAY}", "9") for s, name, year in STEP_DATES]
        return rows("s name time precision", dated)
    if "pq:P512" in query:
        return rows("s name value", [("S1", "P512", "Q400")])
    if "ps:P69" in query:
        return rows("item s of value", STEPS)
    if "FILTER(?pages" in query:
        return rows("item", [("Q300",)])
    if "P279*" in query:
        return rows("item root", ROOTS.items())
    if "skos:altLabel" in query:
        return rows("item name", [(job, name) for job, names in NAMES.items() for name in names])
    if "wdt:P159" in query:
        return rows("item inside", [("Q200", "Q90"), ("Q201", "Q90")])
    assert "wdt:P625" in query
    return rows("item point", [("Q90", "Point(2.35 48.85)"), ("Q270", "Point(21 52.23)")])


@pytest.fixture
def people(monkeypatch, settings, tmp_path, db):
    settings.MEDIA_ROOT = tmp_path / "media"
    monkeypatch.setattr(WikidataPeopleProvider, "_ask", answer)
    monkeypatch.setattr(
        WikidataPeopleProvider,
        "_labels",
        lambda self, session, items: {item: LABELS[item] for item in items if item in LABELS},
    )
    call_command("run_pipeline", "wikidata-people")
    return {person.code: person for person in Person.objects.current()}


def test_people_have_their_domain_and_their_life(people):
    # Dead before the first day of the map.
    assert people.keys() == {"Q1", "Q2", "Q3", "Q4", "Q6"}
    assert "year 1" in Issue.objects.get().reason
    assert {code: person.domains for code, person in people.items()} == {
        "Q1": ["sciences"],
        # He painted and wrote: that is not what he is known for.
        "Q2": ["other"],
        "Q3": ["stage"],
        "Q4": ["arts", "sciences"],
        "Q6": ["other"],
    }
    curie = people["Q1"]
    assert (curie.description, curie.born, curie.died) == ("physicienne", "1867", "1934")
    assert curie.valid_to_latest == date(1934, 7, 5)
    assert people["Q3"].valid_to_precision == "open"
    # Dead, on a day that nobody knows: not for ever on the map.
    assert (people["Q4"].died, people["Q4"].valid_to_latest.year) == ("", 1567)
    assert (people["Q6"].valid_from_precision, people["Q6"].born) == ("open", "4 av. J.-C.")
    assert Domain.objects.count() == 6


def test_steps_are_never_dated_by_guess(people):
    steps = {
        (step.person, step.kind): step for step in Step.objects.current().exclude(kind="death")
    }
    assert {kind for person, kind in steps if person == "Q1"} == {
        "birth", "study", "work", "residence", "award",
    }  # fmt: skip
    # The town of a work is not told a second time, and a little known medal is left out.
    assert Step.objects.filter(person="Q1").count() == 6
    study = steps["Q1", "study"]
    assert (study.title, study.detail, study.location) == (
        "Université de Paris", "doctorat", "Paris",
    )  # fmt: skip
    assert (study.valid_from_earliest.year, float(study.latitude)) == (1891, 48.85)
    assert steps["Q1", "work"].valid_to_precision == "unknown"
    assert steps["Q1", "residence"].valid_from_precision == "unknown"
    assert steps["Q1", "award"].latitude is None
    # Where someone alive lives is not recorded.
    assert ("Q3", "residence") not in steps
    # History books keep the day of the calendar in use.
    assert steps["Q4", "birth"].detail == "15 avril 1452 dans le calendrier julien"
    assert steps["Q1", "birth"].detail == ""


def test_an_import_says_how_much_to_trust_it(people):
    rules = SourceRule.objects.filter(domain="biographies")
    assert set(rules.values_list("dataset__code", "subject_kind", "authority")) == {
        ("wikidata-people", "person", "community"),
        ("wikidata-people", "step", "community"),
    }
    assert Source.objects.get(code="wikidata-people").license == "CC0 1.0"
    call_command("run_pipeline", "wikidata-people")
    assert Person.objects.count() == 5
