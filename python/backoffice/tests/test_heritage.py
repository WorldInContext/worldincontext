"""The world heritage, the monuments and the inventions, from small answers."""

import json
from datetime import date

import pytest
from data_bridge import Fact, Rejection
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_events.models import Event
from django_heritage.models import Kind, Site
from django_temporal_core import PartialDate
from django_temporal_core.models import Source

from worldincontext.providers import wikidata_heritage
from worldincontext.providers.wikidata_dates import in_words, moment
from worldincontext.providers.wikidata_heritage import WikidataHeritageProvider
from worldincontext.providers.wikidata_inventions import WikidataInventionsProvider

DAY = "T00:00:00Z"


@pytest.mark.parametrize(
    ("time", "precision", "expected", "words"),
    [
        ("1889-03-31", "11", PartialDate.day(date(1889, 3, 31)), "1889"),
        ("1163-01-01", "9", PartialDate.year(1163), "1163"),
        ("1850-01-01", "8", PartialDate.decade(1850), "années 1850"),
        ("1200-01-01", "7", PartialDate.century(12), "XIIe siècle"),
        ("0100-01-01", "7", PartialDate.century(1), "Ier siècle"),
        (
            "1000-01-01",
            "6",
            PartialDate.between(date(1, 1, 1), date(1000, 12, 31)),
            "Ier millénaire",
        ),
        # The service counts a year 0: 447 BC is its year -446.
        ("-0446-01-01", "9", None, "447 av. J.-C."),
        ("-0500-01-01", "7", None, "Ve siècle av. J.-C."),
        ("-3000-01-01", "6", None, "IIIe millénaire av. J.-C."),
        ("-10000-01-01", "5", None, "vers 10 000 av. J.-C."),
    ],
)
def test_a_date_is_as_precise_as_the_source(time, precision, expected, words):
    assert moment(time + DAY, precision) == expected
    assert in_words(time + DAY, precision) == words


def test_a_date_that_is_not_known_is_refused():
    with pytest.raises(ValueError, match="not known"):
        moment("t1234", "9")


WORLD_ROWS = [
    # The palace has the number of the whole site, without a date.
    {"item": "Q1", "number": "707", "pages": "87"},
    {"item": "Q2", "number": "707bis", "pages": "5", "start": f"1994-01-01{DAY}"},
    {"item": "Q3", "number": "707bis-001", "pages": "50"},
    {"item": "Q4", "number": "252", "pages": "150"},
    {"item": "Q5", "number": "1156", "pages": "40", "start": f"2004-01-01{DAY}",
     "end": f"2009-01-01{DAY}"},
]  # fmt: skip
PAGES = {"Q4": 150, "Q6": 200, "Q7": 30, "Q8": 12, "Q9": 300, "Q10": 20}
CLASSES = {"Q4": "Q100", "Q6": "Q100", "Q7": "Q100", "Q8": "Q100", "Q9": "Q515", "Q10": "Q100"}
DATES = [
    ("Q4", "built", "1632-01-01", "9"),
    ("Q6", "built", "1200-01-01", "7"),
    ("Q6", "built", "1163-01-01", "9"),
    ("Q10", "built", "-0446-01-01", "9"),
    ("Q10", "gone", "1687-09-26", "11"),
]
CLAIMS = [
    ("Q2", "P2614", "Q901"),
    ("Q4", "P625", "Point(78.041944 27.175)"),
    ("Q4", "P17", "Q668"),
    ("Q6", "P31", "Q100"),
    ("Q6", "P131", "Q90"),
    ("Q6", "P17", "Q142"),
]
PROTECTIONS = [
    {"item": "Q2", "protection": "Q9259", "start": f"1994-01-01{DAY}", "startp": "9"},
    {"item": "Q5", "protection": "Q9259", "start": f"2004-01-01{DAY}", "startp": "9",
     "end": f"2009-01-01{DAY}", "endp": "9"},
    # A mistake: the list did not exist yet.
    {"item": "Q4", "protection": "Q9259", "start": f"1960-01-01{DAY}", "startp": "9"},
    {"item": "Q6", "protection": "Q200", "start": f"1862-01-01{DAY}", "startp": "9"},
    {"item": "Q7", "protection": "Q200", "start": f"1926-04-16{DAY}", "startp": "11"},
    {"item": "Q8", "protection": "Q200"},
]  # fmt: skip
LABELS = {
    "Q2": "ensemble du Potala", "Q4": "Taj Mahal", "Q5": "vallée de l'Elbe", "Q6": "Notre-Dame",
    "Q7": "pont sans date", "Q8": "tour sans aucune date", "Q10": "temple détruit",
    "Q90": "Paris", "Q142": "France", "Q668": "Inde", "Q100": "cathédrale",
    "Q200": "monument historique classé", "Q901": "(iv)", "Q9259": "patrimoine mondial",
}  # fmt: skip


def heritage(self, session, query):
    if "wdt:P757" in query:
        return WORLD_ROWS
    if "COUNT(*)" in query:
        return [{"protection": "Q200", "items": "30000"}, {"protection": "Q9259", "items": "1200"}]
    if "wdt:P1435 ?p ;" in query:
        assert f">= {wikidata_heritage._PAGES}" in query
        return [{"item": item, "pages": str(pages)} for item, pages in PAGES.items()]
    if "P279*" in query:
        return [{"class": "Q100"}] if "Q811979" in query else []
    if "?item ?class" in query:
        return [{"item": item, "class": class_} for item, class_ in CLASSES.items()]
    if "psv:P571" in query:
        return [
            {"item": item, "property": name, "time": time + DAY, "precision": precision}
            for item, name, time, precision in DATES
        ]
    if "pqv:P580" in query:
        return PROTECTIONS
    return [{"item": item, "property": name, "value": value} for item, name, value in CLAIMS]


def named(self, session, items):
    return {item: LABELS[item] for item in items if item in LABELS}


@pytest.fixture
def answers(monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    monkeypatch.setattr(WikidataHeritageProvider, "_ask", heritage)
    monkeypatch.setattr(WikidataHeritageProvider, "_labels", named)


@pytest.mark.django_db
def test_the_heritage_is_imported(answers):
    call_command("run_pipeline", "wikidata-heritage")
    sites = {(site.kind.code, site.code): site for site in Site.objects.current()}
    assert set(sites) == {
        ("world-heritage", "707"), ("world-heritage", "252"), ("world-heritage", "1156"),
        ("monument", "Q4"), ("monument", "Q6"), ("monument", "Q7"), ("monument", "Q10"),
    }  # fmt: skip

    # The dated item is the one on the list, not the best known one.
    potala = sites["world-heritage", "707"]
    assert (potala.name, potala.nature) == ("Ensemble du Potala", "Site culturel")
    assert potala.valid_from_earliest == date(1994, 1, 1)
    # Listed since a year that is not known: only possibly there, since the first list.
    taj = sites["world-heritage", "252"]
    assert (taj.valid_from_earliest, taj.valid_from_latest) == (
        date(1978, 1, 1), date(2004, 12, 31),
    )  # fmt: skip
    assert (taj.built, taj.location, float(taj.latitude)) == ("1632", "Inde", 27.175)
    assert sites["world-heritage", "1156"].valid_to_latest == date(2009, 12, 31)

    church = sites["monument", "Q6"]
    assert (church.starts_when, church.location) == ("built", "Paris, France")
    assert church.nature == "Cathédrale"
    # Its years are written 1163, and 1200 for the whole 12th century.
    assert (church.built, church.valid_from_earliest.year) == ("1163", 1163)
    assert church.protections == [{"name": "monument historique classé", "since": "1862"}]
    bridge = sites["monument", "Q7"]
    assert (bridge.starts_when, bridge.built) == ("listed", "")
    assert bridge.valid_from_earliest == date(1926, 4, 16)
    # Older than the first day of the map.
    temple = sites["monument", "Q10"]
    assert (temple.valid_from_precision, temple.built) == ("open", "447 av. J.-C.")
    assert temple.valid_to_latest == date(1687, 9, 26)

    assert dict(Issue.objects.values_list("key", "reason")).keys() == {"monument/Q8"}
    assert Kind.objects.count() == 2 and Source.objects.get().license == "CC0 1.0"

    call_command("run_pipeline", "wikidata-heritage")
    assert Site.objects.count() == 7


INVENTIONS = [
    ("Q20", "Q30", "1877-01-01", "9"),
    ("Q21", "http://www.wikidata.org/.well-known/genid/1", "1895-11-08", "11"),
    ("Q22", "Q31", "-0140-01-01", "9"),
    ("Q23", "Q31", "1500-01-01", "7"),
    ("Q24", "Q31", "1900-01-01", "9"),
]


def test_inventions_have_their_author_and_place(monkeypatch, tmp_path):
    names = {"Q20": "phonographe", "Q21": "rayons X", "Q22": "papier", "Q23": "idée",
             "Q30": "Thomas Edison", "Q31": "Quelqu'un", "Q40": "États-Unis"}  # fmt: skip

    def ask(self, session, query):
        if "wdt:P61" in query:
            return [
                {"item": item, "person": person, "time": time + DAY, "precision": precision}
                for item, person, time, precision in INVENTIONS
            ]
        return [{"item": "Q20", "country": "Q40"}, {"item": "Q21"}]

    monkeypatch.setattr(WikidataInventionsProvider, "_ask", ask)
    monkeypatch.setattr(
        WikidataInventionsProvider,
        "_labels",
        lambda self, session, items: {item: names[item] for item in items if item in names},
    )
    path = tmp_path / "inventions.json"
    provider = WikidataInventionsProvider()
    provider.fetch(None, path)
    assert json.loads(path.read_text())["items"].keys() == {row[0] for row in INVENTIONS}
    records = list(provider.read(path))
    facts = {record.key: record for record in records if isinstance(record, Fact)}
    assert facts.keys() == {"Q20", "Q21"}
    phonograph, rays = (facts[key].payload for key in ("Q20", "Q21"))
    assert (phonograph.title, phonograph.note) == ("Phonographe", "Par Thomas Edison.")
    assert phonograph.places == (("wikidata", "Q40"),)
    assert phonograph.valid.end.latest == date(1878, 1, 1)
    # An unknown author is not invented, and a known day is one day.
    assert rays.note == ""
    assert (rays.valid.start.latest, rays.valid.end.latest) == (
        date(1895, 11, 8), date(1895, 11, 9),
    )  # fmt: skip
    reasons = {record.key: record.reason for record in records if isinstance(record, Rejection)}
    assert "year 1" in reasons["Q22"] and "imprecise" in reasons["Q23"]
    assert "No name" in reasons["Q24"]


@pytest.mark.django_db
def test_inventions_are_events(monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    content = {
        "items": {"Q20": {"people": [], "dates": [[f"1877-01-01{DAY}", "9"]], "places": ["Q40"]}},
        "labels": {"Q20": "phonographe", "Q40": "États-Unis"},
    }

    def fetch(self, dataset, path):
        path.write_text(json.dumps(content))
        return "0" * 64

    monkeypatch.setattr(WikidataInventionsProvider, "fetch", fetch)
    call_command("run_pipeline", "wikidata-inventions")
    invention = Event.objects.get()
    assert (invention.category.code, invention.deaths) == ("invention", None)
    assert (invention.location, invention.places) == (
        "États-Unis", [{"scheme": "wikidata", "code": "Q40"}],
    )  # fmt: skip
