import csv
import json
from datetime import date

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_data_bridge.models import Run
from django_infrastructures.models import Category, Infrastructure, Kind
from django_temporal_core.models import Source

from worldincontext.providers.emodnet_cables import EmodnetCablesProvider
from worldincontext.providers.ourairports import OurAirportsProvider
from worldincontext.providers.wri_power_plants import WriPowerPlantsProvider


def collection(*features):
    found = [
        {"type": "Feature", "properties": row, "geometry": {"type": kind, "coordinates": at}}
        for row, kind, at in features
    ]
    return json.dumps({"type": "FeatureCollection", "features": found})


def road(kind="Major Highway", scalerank=3, name=None):
    row = {"type": kind, "scalerank": scalerank, "name": name}
    return row, "LineString", [[2, 48], [3, 49]]


def airport(ident, kind="large_airport", scheduled="yes", **more):
    return {
        "id": ident, "ident": ident, "type": kind, "name": f"Airport {ident}",
        "latitude_deg": "49.01", "longitude_deg": "2.55", "municipality": "Paris",
        "scheduled_service": scheduled, "icao_code": "", "iata_code": "",
    } | more  # fmt: skip


def plant(key, **more):
    return {
        "gppd_idnr": key, "name": key, "capacity_mw": "900.0", "latitude": "47.5",
        "longitude": "2.9", "primary_fuel": "Nuclear", "commissioning_year": "1987.6",
        "owner": "EDF", "url": "https://example.org/", "year_of_capacity_data": "2019",
    } | more  # fmt: skip


def cable(layer, number, **row):
    geometry = {"type": "MultiLineString", "coordinates": [[[5, 43], [8, 40]]]}
    return {"type": "Feature", "id": f"{layer}.{number}", "properties": row, "geometry": geometry}


def table(*rows):
    lines = [",".join(rows[0])]
    lines += [",".join(f'"{value}"' for value in row.values()) for row in rows]
    return "\n".join(lines)


@pytest.fixture
def files(tmp_path, settings, monkeypatch):
    """Small answers with the form of the real ones: no test uses the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    answers = {
        "10m_roads.geojson": collection(
            road(name="A6"), road("Unknown", 9), road("Ferry Route", 6)
        ),
        "10m_railroads.geojson": collection(
            ({"featurecla": "Railroad", "scalerank": 4}, "LineString", [[2, 48], [5, 45]]),
            ({"featurecla": "Railroad ferry", "scalerank": 9}, "LineString", [[2, 48], [1, 50]]),
        ),
        "ports.geojson": collection(
            ({"ne_id": 17, "name": "Marseille", "scalerank": 3}, "Point", [5.3, 43.3])
        ),
        "airports.csv": table(airport("LFPG", iata_code="CDG")),
        "database.csv": table(plant("FRA1")),
    }

    def fake_download(url, path, sha256=""):
        (text,) = (text for name, text in answers.items() if url.endswith(name))
        path.write_text(text)
        return sha256 or "0" * 64

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    return answers


@pytest.mark.django_db
def test_each_kind_is_recorded_with_what_its_source_says(files):
    call_command(
        "run_pipeline", "natural-earth-roads", "natural-earth-railways", "natural-earth-ports",
        "ourairports", "wri-power-plants",
    )  # fmt: skip
    assert Run.objects.filter(status="succeeded", is_requested=True).count() == 5
    found = {
        (one.category.kind.code, one.category.code, one.name, one.rank)
        for one in Infrastructure.objects.select_related("category__kind")
    }
    assert found == {
        ("roads", "major", "A6", 1),
        ("roads", "other", "", 2),
        ("roads", "ferry", "", 2),
        ("railways", "railway", "", 1),
        ("railways", "ferry", "", 2),
        ("ports", "seaport", "Marseille", 1),
        ("airports", "large", "Airport LFPG", 1),
        ("power-plants", "nuclear", "FRA1", 1),
    }
    # Nothing says when they opened: they are only shown from a day on which they were seen.
    port = Infrastructure.objects.get(name="Marseille")
    assert (port.valid_from_precision, port.seen_on) == ("unknown", date(2022, 5, 13))
    cdg = Infrastructure.objects.get(code="CDG")
    assert (cdg.valid_from_precision, cdg.valid_to_precision) == ("unknown", "open")
    station = Infrastructure.objects.get(name="FRA1")
    assert (station.valid_from_earliest, station.size) == (date(1987, 1, 1), 900)
    assert (station.valid_to_precision, station.published_on) == ("unknown", date(2021, 12, 31))


@pytest.mark.django_db
def test_the_choices_of_the_admin_are_kept(files):
    call_command("run_pipeline", "ourairports")
    Kind.objects.update(name="Terrains d'aviation")
    Category.objects.filter(code="large").update(name="Hub")
    Source.objects.update(is_published=False)
    files["airports.csv"] = table(airport("LFPG", name="Paris"))
    call_command("run_pipeline", "ourairports")
    assert Infrastructure.objects.current().get().name == "Paris"
    assert Kind.objects.get().name == "Terrains d'aviation"
    assert Category.objects.get(code="large").name == "Hub"
    assert not Source.objects.get().is_published


def read(provider, path, *rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    return list(provider.read(path))


def test_private_and_closed_airfields_are_left_out(tmp_path):
    kept = read(
        OurAirportsProvider(),
        tmp_path / "file",
        airport("large"),
        airport("quiet", "medium_airport", "no"),
        airport("island", "small_airport"),
        airport("farm", "small_airport", "no"),
        airport("hospital", "heliport", "no"),
        airport("gone", "closed"),
        airport("lost", latitude_deg=""),
    )
    assert [(item.key, isinstance(item, Rejection)) for item in kept] == [
        ("large", False), ("quiet", False), ("island", False), ("lost", True),
    ]  # fmt: skip
    assert [item.payload.rank for item in kept[:3]] == [1, 3, 4]


def test_what_a_power_station_lacks_stays_missing(tmp_path):
    undated, unseen, unknown, broken = read(
        WriPowerPlantsProvider(),
        tmp_path / "file",
        plant("a", commissioning_year="", url="ftp://example.org/x"),
        plant("b", commissioning_year="", year_of_capacity_data=""),
        plant("c", primary_fuel="Fusion"),
        plant("d", capacity_mw=""),
    )
    assert undated.payload.valid.start.precision == "unknown"
    assert (undated.payload.seen_on, undated.payload.evidence) == (date(2019, 12, 31), "")
    assert unseen.payload.seen_on == date(2021, 12, 31)
    assert "Fusion" in unknown.reason and "Unreadable" in broken.reason


def test_each_country_says_in_its_own_words_if_a_cable_is_used(tmp_path):
    rows = [
        cable("sigcables", 1, name="CC5", status="1", inst_year="01/05/1995", dism_year=None),
        cable("sigcables", 2, name="T", status="2", inst_year="1/8/1993", dism_year="15/10/2004"),
        cable("shomcables", 1, status="4"),
        cable("shomcables", 2, status=None),
        cable("bshcontiscables", 1, name_="C-Lion", status="inUse"),
        cable("bshcontiscables", 2, name_="Not laid yet", status="Approved"),
        cable("cicacables", 1, name="CABLES DE TELEFONO OPERATIVOS"),
        cable("maltacables", 1, name="Go-2"),
        cable("sigcables", 3, name="New word", status="9", inst_year=None, dism_year=None),
    ]
    path = tmp_path / "cables.json"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": rows}))
    *cables, refused = EmodnetCablesProvider().read(path)
    assert [(one.payload.name, one.payload.category) for one in cables] == [
        ("CC5", "active"),
        ("T", "disused"),
        ("", "disused"),
        ("", "unknown"),
        ("C-Lion", "active"),
        ("", "active"),
        ("Go-2", "unknown"),
    ]
    removed = cables[1].payload.valid
    assert (removed.start.earliest.year, removed.end.earliest.year) == (1993, 2004)
    assert isinstance(refused, Rejection)
