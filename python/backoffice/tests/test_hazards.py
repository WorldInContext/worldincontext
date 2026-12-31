"""Earthquakes and eruptions, from small files with the form of the real ones."""

import csv
import io
import json
import zipfile
from datetime import date

import pytest
from data_bridge import Fact, Rejection
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Place

from worldincontext.history.events.pipelines import Epicentres
from worldincontext.providers import hazel
from worldincontext.providers.earthquakes import EarthquakesProvider
from worldincontext.providers.partial_dates import partial_date
from worldincontext.providers.volcanoes import EruptionsProvider, VolcanoesProvider


def archive(path, **files):
    with zipfile.ZipFile(path, "w") as target:
        for name, content in files.items():
            text = content if isinstance(content, str) else json.dumps(content)
            target.writestr(name.replace("_", "."), text)
    return path


def read(provider, path):
    records = list(provider.read(path))
    facts = {record.key: record.payload for record in records if isinstance(record, Fact)}
    reasons = {record.key: record.reason for record in records if isinstance(record, Rejection)}
    return facts, reasons


def shake(number, year, *day, **more):
    values = {"id": number, "year": year, "country": "JAPAN", "locationName": "JAPAN:  HONSHU"}
    names = ("month", "day", "hour", "minute")
    return values | dict(zip(names, day, strict=False)) | more


def strong(number, time, latitude, longitude, place="Fiji region", mag="7.1"):
    return {
        "id": number, "time": f"{time}Z", "latitude": latitude, "longitude": longitude,
        "place": place, "mag": mag, "depth": "10.4",
    }  # fmt: skip


def table(rows):
    text = io.StringIO()
    writer = csv.DictWriter(text, rows[0])
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue()


POINT = {"latitude": 38.297, "longitude": 142.373}


def test_the_two_lists_of_earthquakes_become_one(tmp_path):
    path = archive(
        tmp_path / "earthquakes.zip",
        noaa_json=[
            shake(
                1, 2011, 3, 11, 5, 46, **POINT,
                eqMagnitude=9.1, eqDepth=29, deaths=1474, deathsTotal=18423, tsunamiEventId=5,
            ),
            shake(2, 1703, 12, deathsAmountOrder=4),
            shake(3, -2000),
            shake(4, 1900, country="ATLANTIS"),
        ],
        usgs_csv=table([
            # The same one, seen a little further and later.
            strong("a", "2011-03-11T05:46:24.120", "38.1", "142.9"),
            # An aftershock, then another one elsewhere at the same time.
            strong("b", "2011-03-11T06:15:40.280", "36.281", "141.111", "Hokota, Japan", "7.9"),
            strong("c", "2011-03-11T05:47:00.000", "-18", "-178", "southern East Pacific Rise"),
            strong("d", "2012-01-01T00:00:00.000", "-18", "-178"),
        ]),
    )  # fmt: skip
    facts, reasons = read(EarthquakesProvider(), path)
    assert set(facts) == {"noaa/1", "noaa/2", "usgs/b", "usgs/c", "usgs/d"}
    assert "before the year 1" in reasons["noaa/3"]
    assert "ATLANTIS" in reasons["noaa/4"]

    great = facts["noaa/1"]
    assert (great.title, great.location) == ("Japon, magnitude 9,1", "JAPAN: HONSHU")
    # With those of the tsunami.
    assert great.deaths == 18423
    assert great.valid == TemporalRange(date(2011, 3, 11), date(2011, 3, 12))
    assert great.places == (("epicentre", "38.297,142.373"),)
    assert great.note == "Profondeur : 29 km. Il a provoqué un tsunami."

    old = facts["noaa/2"]
    assert (old.title, old.places, old.deaths) == ("Japon", (), None)
    assert old.valid.start == PartialDate.month(1703, 12)
    assert old.valid.end == PartialDate.between(date(1703, 12, 2), date(1704, 1, 1))
    assert "plus de 1 000 morts" in old.note

    titles = [facts[f"usgs/{key}"].title for key in "bcd"]
    assert titles == ["Japon, magnitude 7,9", "Magnitude 7,1", "Fidji, magnitude 7,1"]


@pytest.mark.django_db
def test_epicentres_can_be_drawn():
    Place.objects.create(scheme="epicentre", code="38.297,-142.373")
    [fact] = Epicentres().facts(None, None)
    assert fact.payload.name == "Épicentre 38,30° N 142,37° O"
    assert (float(fact.payload.latitude), float(fact.payload.longitude)) == (38.297, -142.373)


def eruption(number, volcano, start, end=(None, None, None), **changes):
    values = {"Activity_Type": "Confirmed Eruption", "ActivityArea": None}
    values |= {"Eruption_Number": number, "Volcano_Number": volcano, "Volcano_Name": f"V{volcano}"}
    values["ExplosivityIndexMax"] = 3
    for side, day in (("Start", start), ("End", end)):
        values |= dict(
            zip((f"{side}Date{name}" for name in ("Year", "Month", "Day")), day, strict=True)
        )
        for name in ("YearModifier", "YearUncertainty", "DayModifier", "DayUncertainty"):
            values[f"{side}Date{name}"] = None
    return values | changes


def layer(*rows, point=(15, 37.7)):
    geometry = {"type": "Point", "coordinates": point}
    return {"features": [{"properties": row, "geometry": geometry} for row in rows]}


def harm(number, volcano, *day, **more):
    return shake(number, *day, volcanoLocationNewNum=volcano, name="Nyos", location="Africa-W") | {
        **more
    }


def test_eruptions_have_their_dates_and_deaths(tmp_path):
    path = archive(
        tmp_path / "eruptions.zip",
        eruptions_json=layer(
            eruption(1, 10, (1902, 4, 23), (1905, 10, 5)),
            eruption(2, 20, (2020, 6, 14), (2026, 10, 25)),
            eruption(3, 30, (79, 10, 24), (79, 10, 28)),
            eruption(4, 30, (1500, 0, 0)),
            eruption(5, 30, (1600, 0, 0), StartDateYearUncertainty=50),
            eruption(6, 30, (-50, 0, 0)),
            eruption(7, 30, (1800, 1, 1), Activity_Type="Uncertain Eruption"),
            eruption(8, 30, (1700, 5, 16), (1700, 6, 0), StartDateDayUncertainty=15),
            eruption(9, 30, (1900, 5, 1), (1901, 5, 1), EndDateDayModifier=">"),
        ),
        recent_json=layer({"Activity_ID": 2, "ContinuingEruption": "True"}),
        noaa_json=[
            harm(1, 10, 1902, 5, 8, deaths=28000),
            harm(2, 30, 79, 8, 25, deathsTotal=2100),
            harm(3, 40, 1986, 8, 21, deaths=1700),
            harm(4, 40, 1169, 2, 4, deaths=16000, earthquakeEventId=421),
            harm(5, 9, 1903, 1, 1),
            harm(6, 30, 1900, 6, 1, deaths=5),
            harm(7, 30, 1901, 1, 1, deaths=7),
        ],
    )
    facts, reasons = read(EruptionsProvider(), path)
    assert set(facts) == {f"gvp/{number}" for number in (1, 2, 3, 4, 8, 9)} | {"noaa/3"}
    assert "too imprecise" in reasons["gvp/5"]
    assert "before the year 1" in reasons["gvp/6"]
    assert "earthquake" in reasons["noaa/4"]

    pelee = facts["gvp/1"]
    assert (pelee.title, pelee.deaths) == ("V10", 28000)
    assert pelee.valid == TemporalRange(date(1902, 4, 23), date(1905, 10, 6))
    assert pelee.places == (("gvp-volcano", "10"),)
    assert "3 sur 8" in pelee.note
    # It goes on: the last day known is not its end.
    assert facts["gvp/2"].valid.end == PartialDate.unknown()
    # The two sources do not agree on the day.
    assert facts["gvp/3"].deaths == 2100
    assert "fin n'est pas connue" in facts["gvp/4"].note
    assert facts["gvp/4"].valid.end.latest == date(1501, 1, 1)
    assert facts["gvp/8"].valid.start == PartialDate.between(date(1700, 5, 1), date(1700, 5, 31))
    assert facts["gvp/9"].valid.end.latest == date(1902, 1, 1)
    # Nothing says whether some were counted twice.
    assert facts["gvp/9"].deaths is None
    assert "5 (1900), 7 (1901)" in facts["gvp/9"].note

    nyos = facts["noaa/3"]
    assert (nyos.category, nyos.title, nyos.deaths) == ("volcanic-accident", "Nyos", 1700)


def test_a_volcano_is_given_once(tmp_path):
    path = tmp_path / "volcanoes.json"
    row = {"Volcano_Number": 211060, "Volcano_Name": "Etna"}
    path.write_text(json.dumps(layer(row, row)))
    [fact] = VolcanoesProvider().read(path)
    assert (fact.key, fact.payload.name) == ("211060", "Etna")
    assert (float(fact.payload.latitude), float(fact.payload.longitude)) == (37.7, 15)


def test_every_page_of_the_noaa_is_read(monkeypatch):
    def download(url, path):
        page = int(url.rpartition("=")[2])
        path.write_text(json.dumps({"items": [{"id": 3 - page}], "totalPages": 2}))

    monkeypatch.setattr(hazel, "download", download)
    assert json.loads(hazel.download_events("volcanoes")) == [{"id": 1}, {"id": 2}]


def test_a_partial_date_is_as_precise_as_the_source():
    assert partial_date(1700, 0, 0) == PartialDate.year(1700)
    assert partial_date(1700, 2) == PartialDate.month(1700, 2)
    assert partial_date(1700, 2, 3) == PartialDate.day(date(1700, 2, 3))
