"""Epidemics and their places, from small files with the form of the real ones."""

from datetime import date

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_events.models import Category, Event, Place, Source
from openpyxl import Workbook

from worldincontext.providers import epidemics, wikidata_companies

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


def entity(label, point=None, area=None, unit="Q712226"):
    def claim(value):
        return [{"rank": "normal", "mainsnak": {"datavalue": {"value": value}}}]

    claims = {}
    if point:
        claims["P625"] = claim({"latitude": point[0], "longitude": point[1]})
    if area:
        address = f"http://www.wikidata.org/entity/{unit}"
        claims["P2046"] = claim({"amount": area, "unit": address})
    return {"labels": {"fr": {"value": label}} if label else {}, "claims": claims}


ENTITIES = {
    "Q84": entity("Londres", (51.507222, -0.1275), "+1572"),
    "Q100": entity("Boston", (42.36, -71.058), "+100", "Q232291"),
    "Q288": entity("Tours", (47.39361111, 0.68916666)),
    "Q1036": entity(None),
}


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

    def ask(session, *, ids, **query):
        return {"entities": {item: ENTITIES[item] for item in ids.split("|")}}

    monkeypatch.setattr(wikidata_companies, "ask", ask)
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
