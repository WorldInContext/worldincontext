"""Epidemics and their places, from small files with the form of the real ones."""

import csv
import io
import json
import zipfile
from datetime import date

import pytest
from data_bridge import Fact, Rejection
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_events.models import Category, Event, Place
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source
from openpyxl import Workbook

from worldincontext.history.events.pipelines import ConflictCells
from worldincontext.providers import epidemics
from worldincontext.providers.ucdp import UcdpProvider, middle_of
from worldincontext.providers.wikidata_events import WikidataEventsProvider
from worldincontext.providers.wikidata_places import WikidataPlacesProvider

ROWS = [
    ("London and Boston", 1721, 1722, 0, "Smallpox", "Kohn, 1999", "Sum of both"),
    ("  France, Tours", 1818, 1821, -999, "Diphtheria", "Kohn, 1999", " "),
    ("Pandemic Spanish flu", 1918, 1920, 32000, "Influenza", "Patterson, 1991", None),
    ("Uganda", 1900, 1900, 0.033, "Plague", "Kohn, 1999", None),
    ("Uganda", 1900, 1900, 4.1, "Plague", "Kohn, 1999", None),
    ("USA Civil War", 1716, 1716, 7.1, "Smallpox", "Fenner, 1988", None),
    ("Atlantis", 1600, 1600, 1, "Plague", "Plato", None),
    ("Paris", 1576, 1575, 1, "Plague", "Kohn, 1999", None),
    ("If you are using these data please cite:", None, None, None, None, None, None),
]


NAMES = {"Q84": "Londres", "Q100": "Boston", "Q288": "Tours"}
#: London and Boston have an area, and one place of Tours another point.
POINTS = [
    {"item": "Q84", "point": "Point(-0.1275 51.507222222)", "area": "1572000000"},
    {"item": "Q100", "point": "Point(-71.058 42.36)", "area": "258998800"},
    {"item": "Q288", "point": "Point(0.7 47.4)"},
    {"item": "Q288", "point": "Point(0.68916666 47.39361111)"},
    {"item": "Q1036"},
]


@pytest.fixture
def source(tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    book = Workbook()
    book.active.append(["Location", "Start Year", "End Year", "# deaths (thousands)"])
    for place, start, end, deaths, *rest in ROWS:
        book.active.append([place, start, end, deaths, None, None, None, *rest])
    path = tmp_path / "source.xlsx"
    book.save(path)

    def fetch(self, dataset, target):
        target.write_bytes(path.read_bytes())
        return "0" * 64

    monkeypatch.setattr(epidemics.EpidemicsProvider, "fetch", fetch)

    def ask(self, session, query):
        if "rdfs:label" in query:
            return [
                {"item": item, "label": name, "language": "fr"}
                for item, name in NAMES.items()
                if f"wd:{item} " in query
            ]
        return [row for row in POINTS if f"wd:{row['item']} " in query]

    monkeypatch.setattr(WikidataPlacesProvider, "_ask", ask)
    return path


@pytest.mark.django_db
def test_epidemics_are_imported_with_what_is_known(source):
    call_command("run_pipeline", "marani-epidemics", "event-places")
    events = {event.title: event for event in Event.objects.current()}
    smallpox = events["Variole"]
    assert (smallpox.deaths, smallpox.deaths_below) == (None, 10000)
    assert smallpox.places == [
        {"scheme": "wikidata", "code": "Q84"},
        {"scheme": "wikidata", "code": "Q100"},
    ]
    assert (smallpox.citation, smallpox.note) == ("Kohn, 1999", "Sum of both")
    # Possible from the first day of 1721 to the last one of 1722.
    assert smallpox.valid_from_earliest == date(1721, 1, 1)
    assert smallpox.valid_to_latest == date(1723, 1, 1)

    diphtheria = events["Diphtérie"]
    assert (diphtheria.deaths, diphtheria.deaths_below, diphtheria.note) == (None, None, "")
    flu = events["Grippe espagnole"]
    assert (flu.deaths, flu.places) == (32_000_000, [])
    # Two epidemics with the same place, years and disease stay two.
    plagues = Event.objects.current().filter(title="Peste").values_list("deaths", flat=True)
    assert sorted(plagues) == [33, 4100]

    assert Category.objects.get().name == "Épidémie"
    assert Source.objects.get().license == "CC BY 4.0"
    issues = dict(Issue.objects.values_list("key", "reason"))
    assert set(issues) == {
        "USA Civil War/1716-1716/Smallpox",
        "Atlantis/1600-1600/Plague",
        "Paris/1576-1575/Plague",
        "place/Pandemic Spanish flu",
        "Q1036",
    }


@pytest.mark.django_db
def test_places_have_a_name_a_point_and_a_size(source):
    call_command("run_pipeline", "marani-epidemics", "event-places")
    places = {
        place.name: (place.latitude, place.area_km2 and float(place.area_km2))
        for place in Place.objects.all()
    }
    assert places.pop("Londres")[1] == 1572
    assert places.pop("Boston")[1] == 259
    assert float(places.pop("Tours")[0]) == 47.393611
    # Without a name, the place waits for one.
    assert places == {"": (None, None)}


def test_the_table_of_places_is_whole():
    for location, row in epidemics.places().items():
        listed = [part for part in row["places"].split("; ") if part]
        assert len(epidemics.items_of(row)) == len(listed), location
        assert len(set(listed)) == len(listed), location
        # What has no place says why.
        assert listed or row["left_out"], location


def test_a_row_that_cannot_be_read_is_set_aside(source):
    records = list(epidemics.EpidemicsProvider().read(source))
    reasons = [record.reason for record in records if isinstance(record, Rejection)]
    assert any("not in our tables" in reason for reason in reasons)
    assert any("Unreadable row" in reason for reason in reasons)


ANSWERS = {
    "events": {
        "Q1": {
            "kind": "war",
            "part_of": [],
            "dates": {
                "P580": [["1337-05-24T00:00:00Z", "11", False]],
                "P582": [["1453-01-01T00:00:00Z", "9", False]],
            },
            "claims": {"P276": ["Q46", "Q142"], "P710": ["Q142"], "P1120": ["2300000", "3500000"]},
        },
        "Q2": {
            "kind": "fight",
            "part_of": ["Q1"],
            "has_point": True,
            "dates": {"P585": [["1415-11-03T00:00:00Z", "11", True]]},
            "claims": {"P276": ["Q3"], "P1120": ["6000"]},
        },
        "Q4": {
            "kind": "treaty",
            "part_of": [],
            "claims": {"P17": ["Q142"]},
            "dates": {
                "P585": [["1919-06-28T00:00:00Z", "11", False]],
                "P582": [["1935-01-01T00:00:00Z", "9", False]],
            },
        },
        # It goes on: the day of a war is only its first one.
        "Q5": {
            "kind": "war",
            "part_of": [],
            "claims": {},
            "dates": {
                "P580": [["2022-02-24T00:00:00Z", "11", False]],
                "P585": [["2022-02-24T00:00:00Z", "11", False]],
            },
        },
        "Q6": {
            "kind": "war",
            "part_of": [],
            "claims": {},
            "dates": {"P580": [["-0264-01-01T00:00:00Z", "9", False]]},
        },
        "Q7": {
            "kind": "war",
            "part_of": [],
            "claims": {},
            "dates": {"P580": [["1700-01-01T00:00:00Z", "9", False]]},
        },
        "Q8": {"kind": "fight", "part_of": [], "claims": {}, "dates": {}},
        "Q9": {"kind": "fight", "part_of": [], "claims": {}, "dates": {}},
    },
    "labels": {
        "Q1": "guerre de Cent Ans",
        "Q2": "bataille d'Azincourt",
        "Q3": "Azincourt",
        "Q4": "traité de Versailles",
        "Q5": "guerre récente",
        "Q6": "guerre punique",
        "Q7": "guerre sans fin",
        "Q8": "bataille sans date",
        "Q46": "Europe",
        "Q142": "France",
    },
}


def test_wars_and_battles_are_read_with_what_is_known(tmp_path):
    path = tmp_path / "events.json"
    path.write_text(json.dumps(ANSWERS))
    records = {record.key: record for record in WikidataEventsProvider().read(path)}
    facts = {key: record.payload for key, record in records.items() if isinstance(record, Fact)}
    assert set(facts) == {"Q1", "Q2", "Q4", "Q5"}
    assert "before the year 1" in records["Q6"].reason
    assert "no end" in records["Q7"].reason
    assert "no date" in records["Q8"].reason

    war, battle = facts["Q1"], facts["Q2"]
    assert (war.title, war.location) == ("Guerre de Cent Ans", "Europe, France")
    # A mark in the middle of Europe would say nothing.
    assert war.places == (("wikidata", "Q142"),)
    assert war.valid.end == PartialDate.between(date(1453, 1, 2), date(1454, 1, 1))
    # Two estimates: neither is given as the number.
    assert war.deaths is None
    assert "de 2 300 000 à 3 500 000 morts" in war.note

    assert (battle.part_of, battle.places) == (("Q1",), (("wikidata", "Q2"),))
    assert battle.valid == TemporalRange(date(1415, 11, 3), date(1415, 11, 4))
    assert battle.deaths == 6000
    assert "le 25 octobre 1415" in battle.note
    # The day of the signature, not the time in force.
    assert facts["Q4"].valid == TemporalRange(date(1919, 6, 28), date(1919, 6, 29))
    assert facts["Q5"].valid.end == PartialDate.unknown()


def test_a_battle_is_part_of_its_nearest_war(monkeypatch):
    wholes = {"Q1": ["Q2"], "Q2": ["Q3", "Q4"], "Q5": ["Q3", "Q2"], "Q6": ["Q6"]}

    def ask(self, session, query):
        return [
            {"item": item, "whole": whole}
            for item, above in wholes.items()
            if f"wd:{item} " in query
            for whole in above
        ]

    monkeypatch.setattr(WikidataEventsProvider, "_ask", ask)
    # Q2 is a campaign. Among two wars as near, the best known comes first.
    parents = WikidataEventsProvider()._parents(None, ["Q1", "Q5", "Q6"], {"Q3": 5, "Q4": 90})
    assert parents == {"Q1": ["Q4", "Q3"], "Q5": ["Q3"]}


def fight(number, conflict, day, **changes):
    values = {
        "id": number, "year": day[:4], "code_status": "Clear", "type_of_violence": "1",
        "conflict_new_id": conflict, "conflict_name": "Syria: Government", "where_prec": "1",
        "priogrid_gid": "181806", "country": "Syria", "date_prec": "1",
        "date_start": f"{day} 00:00:00.000", "date_end": f"{day} 00:00:00.000", "best": "10",
    }  # fmt: skip
    return values | changes


def write_fights(path, final, **candidates):
    def table(rows):
        text = io.StringIO()
        writer = csv.DictWriter(text, rows[0])
        writer.writeheader()
        writer.writerows(rows)
        return text.getvalue()

    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr("GEDEvent.csv", table(final))
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("final.zip", inner.getvalue())
        for name, rows in candidates.items():
            archive.writestr(f"{name}.csv", table(rows))


def test_fights_are_counted_by_conflict_and_month(tmp_path):
    path = tmp_path / "ucdp.zip"
    groups = {"type_of_violence": "2", "conflict_name": "Fur - Zaghawa", "best": "3"}
    write_fights(
        path,
        [
            fight("1", "299", "2012-03-05"),
            fight("2", "299", "2012-03-09", priogrid_gid="181807", best="0"),
            # Not placed, but its deaths count.
            fight("3", "299", "2012-03-10", where_prec="6", priogrid_gid="1"),
            fight("4", "299", "2012-03-20", date_prec="5", date_end="2012-06-02 00:00:00.000"),
            fight("5", "299", "2012-04-02", type_of_violence="3"),
            fight("6", "299", "2020-01-01", best="0"),
            fight("7", "800", "2020-02-01", **groups),
        ],
        a=[fight("8", "299", "2021-01-07"), fight("9", "299", "2021-01-08", code_status="Check")],
        b=[fight("8", "299", "2021-01-07"), fight("10", "299", "2020-05-07")],
    )
    records = list(UcdpProvider().read(path))
    facts = {record.key: record.payload for record in records if isinstance(record, Fact)}
    assert set(facts) == {
        "299/2012-03", "299/month/2012-03", "299/month/2012-03/2012-06",
        "299/2020-01", "299/month/2020-01", "299/month/2021-01",
        # Few died in this conflict between groups: only its months are kept.
        "800/month/2020-02",
    }  # fmt: skip
    first, march = facts["299/2012-03"], facts["299/month/2012-03"]
    assert (first.title, first.location) == ("Syrie, pour le gouvernement", "Syrie")
    assert first.valid == TemporalRange(date(2012, 3, 1), date(2012, 7, 1))
    assert (first.deaths, march.deaths) == (30, 20)
    assert march.places == (("prio-grid", "181806"), ("prio-grid", "181807"))
    assert march.part_of == (first.code,)
    # Somewhere in four months.
    assert facts["299/month/2012-03/2012-06"].valid == first.valid
    # Fights in the last year known: nothing says that it is over.
    assert facts["299/2020-01"].valid.end == PartialDate.unknown()
    # Nobody counted zero deaths: the source only has no number.
    assert facts["299/month/2020-01"].deaths is None
    reasons = [record.reason for record in records if isinstance(record, Rejection)]
    assert len(reasons) == 2 and all(reason.startswith("1 fights") for reason in reasons)


def test_a_cell_has_its_middle():
    # Medea, Algeria: 36.26 N, 2.75 E.
    assert middle_of("181806") == (36.25, 2.75)


@pytest.mark.django_db
def test_the_cells_of_the_fights_can_be_drawn():
    Place.objects.create(scheme="prio-grid", code="181806")
    pipeline = ConflictCells()
    [fact] = pipeline.facts(None, None)
    assert 2400 < fact.payload.area_km2 < 2600
    assert (float(fact.payload.latitude), float(fact.payload.longitude)) == (36.25, 2.75)
