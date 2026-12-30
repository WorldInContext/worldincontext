"""The cities of the countries, read from small files with the columns of the real ones."""

import json
import zipfile
from contextlib import contextmanager
from datetime import date
from urllib.parse import parse_qs, urlsplit

import openpyxl
import pytest
from data_bridge import Rejection
from django.contrib.gis.gdal import DataSource
from django.core.management import call_command
from django_data_bridge.models import Run
from django_geography_core.models import GeometryVersion, Perspective, TerritoryRelation
from test_borders import box, sources  # noqa: F401
from test_divisions import division, geojson, periods, surface

from worldincontext.geography.borders.records import KnownTerritory
from worldincontext.providers import bkg_gemeinden, census_places_outlines, ign, ign_communes


def split(records):
    records = list(records)
    rejected = [record.key for record in records if isinstance(record, Rejection)]
    return [record for record in records if not isinstance(record, Rejection)], rejected


def said(records, territory):
    return sorted(found[:4] for found in periods(records, territory))


def commune(code, name, since="1943-01-01", until=None):
    row = {"code": code, "intitule": name, "dateCreation": since, "uri": f"{code}/{since}"}
    return row | ({"dateSuppression": until} if until else {})


def drawn(geometry, **properties):
    return {"properties": properties, "geometry": geometry}


@pytest.fixture
def french_file(tmp_path):
    path = tmp_path / "a.zip"
    content = {
        "edition": 2026,
        "codes": [
            commune("49007", "Angers", until="2000-01-01"),
            commune("49007", "Angers", "2000-01-01"),
            commune("49018", "Baugé", until="2013-01-01"),
            commune("49018", "Baugé-en-Anjou", "2013-01-01"),
            commune("49101", "Clefs", until="2013-01-01"),
            commune("49300", "Saint-Martin", until="1973-01-01"),
            commune("49302", "Perdue", until="1973-01-01"),
            commune("49400", "Nouvelle", "2000-01-01"),
            commune("49401", "Isolée", "2000-01-01"),
            commune("78018", "Argenteuil", until="1968-01-01"),
            commune("95018", "Argenteuil", "1968-01-01"),
            commune("91001", "Aïn Benian", until="1962-07-05"),
            # The new municipality has the code of one part, then of the other.
            commune("49069", "Champtoceaux", until="2015-12-15"),
            commune("49126", "Drain", until="2015-12-15"),
            commune("49069", "Orée d'Anjou", "2015-12-15", "2025-01-01"),
            commune("49126", "Orée d'Anjou", "2025-01-01"),
            # It changed department on the day it was absorbed.
            commune("49144", "Freigné", until="2018-01-01"),
            commune("44225", "Freigné", "2018-01-01", "2018-01-01"),
            commune("44180", "Vallons-de-l'Erdre", "2018-01-01"),
            commune("44180", "Saint-Mars", until="2018-01-01"),
            # Its outline is the one of the whole, by mistake.
            commune("22050", "Dinan", until="2018-01-01"),
            commune("22050", "Dinan", "2018-01-01"),
            commune("22123", "Léhon", until="2018-01-01"),
            # After the day of the outlines.
            commune("49500", "Future", "2026-03-01"),
        ],
        "communes": [
            drawn(box(0, 10, 0, 10), code_insee="49007"),
            drawn(box(10, 20, 0, 10), code_insee="49018"),
            drawn(box(-2, 0, 0, 10), code_insee="49400"),
            drawn(box(30, 31, 0, 10), code_insee="49401"),
            drawn(box(50, 51, 0, 10), code_insee="95018"),
            drawn(box(60, 63, 0, 10), code_insee="49126"),
            drawn(box(70, 73, 0, 10), code_insee="44180"),
            drawn(box(80, 82, 0, 10), code_insee="22050"),
        ],
        "former": [
            drawn(box(15, 20, 0, 10), code_insee="49101"),
            drawn(box(60, 62, 0, 10), code_insee="49069"),
            drawn(box(62, 63, 0, 10), code_insee="49126"),
            drawn(box(72, 73, 0, 10), code_insee="44225"),
            drawn(box(80, 82, 0, 10), code_insee="22123"),
        ],
        "sheets": [
            drawn(box(0, 1, 0, 4), code_insee="49007", com_abs="300"),
            drawn(box(0, 1, 4, 10), code_insee="49007", com_abs="300"),
        ],
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, part in content.items():
            archive.writestr(name, json.dumps(part))
    return path


def test_the_municipalities_of_france_come_back(french_file):
    records, rejected = split(ign_communes.IgnCommunesProvider().read(french_file))
    assert said(records, "fr/commune/49018") == [
        ("[1943-01-01, 2013-01-01)", 50, "Baugé", "49018"),
        ("[2013-01-01, ..)", 100, "Baugé-en-Anjou", "49018"),
    ]
    assert said(records, "fr/commune/49101") == [("[1943-01-01, 2013-01-01)", 50, "Clefs", "49101")]
    # The land registry still has the outline of this one, in two sheets.
    assert said(records, "fr/commune/49300")[0][:2] == ("[1943-01-01, 1973-01-01)", 10)
    # Another one was made of a part of its neighbour.
    assert said(records, "fr/commune/49400") == [("[2000-01-01, ..)", 20, "Nouvelle", "49400")]
    assert [area for _, area, *_ in said(records, "fr/commune/49007")] == [110, 120, 100]
    # Nobody says what this one was made of: before, its land belongs to no one.
    assert said(records, "fr/commune/49401") == [("[2000-01-01, ..)", 10, "Isolée", "49401")]
    assert said(records, "fr/commune/49126") == [
        ("[1943-01-01, 2015-12-15)", 20, "Champtoceaux", "49069"),
        ("[2015-12-15, 2025-01-01)", 30, "Orée d'Anjou", "49069"),
        ("[2025-01-01, ..)", 30, "Orée d'Anjou", "49126"),
    ]
    assert said(records, "fr/commune/49126-2015-12-15") == [
        ("[1943-01-01, 2015-12-15)", 10, "Drain", "49126")
    ]
    assert said(records, "fr/commune/49144") == [
        ("[1943-01-01, 2018-01-01)", 10, "Freigné", "49144")
    ]
    # The same municipality, whose department changed.
    argenteuil = sorted(periods(records, "fr/commune/95018"), key=lambda found: found[0])
    assert [(valid, code, parent[0].key) for valid, _, _, code, parent in argenteuil] == [
        ("[1943-01-01, 1968-01-01)", "78018", "fr/departement/78-seine-et-oise"),
        ("[1968-01-01, ..)", "95018", "fr/departement/95"),
    ]
    # Nobody has the outline of this one: its land stays where it is now.
    assert rejected == ["commune/22123/2018-01-01", "commune/49302/1973-01-01"]
    assert [area for _, area, *_ in said(records, "fr/commune/22050")] == [20, 20]
    assert len({record.territory for record in records}) == 12


def test_the_municipalities_are_asked_page_by_page(tmp_path, monkeypatch):
    asked = []

    def download(url, path):
        query = {name: value for name, (value,) in parse_qs(urlsplit(url).query).items()}
        start = int(query.get("STARTINDEX", 0))
        asked.append((start, query.get("SORTBY")))
        found = [{"id": f"c.{n}"} for n in range(start, min(start + 2, 5))]
        path.write_text(json.dumps({"features": found}))

    monkeypatch.setattr(ign, "download", download)
    monkeypatch.setattr(ign, "_PAGE", 2)
    found = ign.features("https://example.org", "communes", tmp_path / "a", sort="code")
    assert [feature["id"] for feature in found] == [f"c.{n}" for n in range(5)]
    assert asked == [(0, "code"), (2, "code"), (4, "code")]


@pytest.fixture
def german_file(tmp_path, monkeypatch):
    def gemeinde(key, name, west, east, land=4):
        shape = box(500_000 + west * 1000, 500_000 + east * 1000, 5_500_000, 5_510_000)
        return {"AGS": key, "GEN": name, "GF": land}, shape

    editions = {
        1998: [
            gemeinde("01001001", "Alt", 0, 10),
            gemeinde("01001002", "Berg", 10, 14),
            gemeinde("01001003", "Dorf", 14, 20),
            gemeinde("01001004", "See", 20, 30, land=1),
        ],
        2018: [gemeinde("01001001", "Neu", 0, 14), gemeinde("01002003", "Dorf", 14, 20)],
    }
    book = openpyxl.Workbook()
    day = date(2005, 7, 1)
    for old, old_name, kind, area, new, new_name in [
        ("01001002", "Berg", "1", 4000, "01001001", "Alt, Stadt"),
        ("01001001", "Alt, Stadt", "4", None, "01001001", "Neu, Stadt"),
        ("01001003", "Dorf", "3", None, "01002003", "Dorf"),
        # A field changes hands: too small to be drawn.
        ("01001003", "Dorf", "2", 0.5, "01001001", "Alt, Stadt"),
    ]:
        book.active.append(
            [1, "Gemeinde", "", old, old_name, kind, area, "", "", new, new_name, day, day]
        )
    book.active.insert_rows(1)
    book.active["G1"] = "Fläche ha"
    path = tmp_path / "a.zip"
    book.save(tmp_path / "a.xlsx")
    with zipfile.ZipFile(path, "w") as archive:
        archive.write(tmp_path / "a.xlsx", "changes-2005.xlsx")
        for year in editions:
            archive.writestr(f"vg250-{year}.zip", "")

    @contextmanager
    def layer(path, member, *, archived_in, encoding):
        year = int(archived_in[6:10])
        file = tmp_path / f"{year}.json"
        # The oldest edition has the number of the zone before the coordinates.
        rows = [
            (values, box(west + offset, east + offset, south, north))
            for offset in [32_000_000 if year == 1998 else 0]
            for values, shape in editions[year]
            for (west, south), _, (east, north), *_ in shape["coordinates"]
        ]
        file.write_text(geojson(rows, "urn:ogc:def:crs:EPSG::25832"))
        yield DataSource(file)[0]

    monkeypatch.setattr(bkg_gemeinden, "zipped_layer", layer)
    return path


def test_the_reforms_change_the_municipalities_of_germany(german_file):
    records, rejected = split(bkg_gemeinden.BkgGemeindenProvider().read(german_file))
    assert rejected == []

    def widths(key):
        """The surface in square kilometres, more or less."""
        found = [record for record in records if record.territory == f"de/gemeinde/{key}"]
        return sorted(
            (
                str(record.valid),
                record.names["de"],
                record.codes["de-ags"],
                record.part_of[0].code,
                _square_kilometres(record.geometry),
            )
            for record in found
        )

    assert widths("01001001") == [
        ("[1998-01-01, 2005-07-01)", "Alt", "01001001", "01001", 100),
        ("[2005-07-01, ..)", "Neu", "01001001", "01001", 140),
    ]
    assert widths("01001002") == [("[1998-01-01, 2005-07-01)", "Berg", "01001002", "01001", 40)]
    # The key changes with the district, and the municipality stays the same.
    assert widths("01002003") == [
        ("[1998-01-01, 2005-07-01)", "Dorf", "01001003", "01001", 60),
        ("[2005-07-01, ..)", "Dorf", "01002003", "01002", 60),
    ]
    assert len({record.territory for record in records}) == 3


def _square_kilometres(geometry):
    shape = surface(geometry)
    shape.transform(25832)
    return round(shape.area / 1e6)


@pytest.fixture
def american_file(tmp_path):
    path = tmp_path / "a.zip"
    old = {"ST": "06", "PL_FIPS": "53000", "NAME": "Pen#asco city"}
    editions = {
        "1990/pl06_d90_shp.zip": [
            (old, box(0, 10, 0, 10)),
            (old | {"PL_FIPS": "99999", "NAME": "Remainder"}, box(10, 20, 0, 10)),
        ],
        "1990/pl70_d90_shp.zip": [
            ({"ST": "70", "PL_FIPS": "00100", "NAME": "Koror CDP"}, box(50, 51, 0, 1))
        ],
        "2000/pl06_d00_shp.zip": [
            ({"STATE": "06", "PLACEFP": "53000", "NAME": "Peñasco"}, box(0, 10.1, 0, 10))
        ],
        "2010/gz_2010_06_160_00_500k.zip": [
            ({"STATE": "06", "PLACE": "53000", "NAME": "Peñasco"}, box(0, 15, 0, 10))
        ],
        "2020/cb_2020_us_place_500k.zip": [
            ({"STATEFP": "72", "PLACEFP": "00001", "NAME": "Adjuntas"}, box(70, 71, 0, 1))
        ],
        "2025/cb_2025_us_place_500k.zip": [
            ({"STATEFP": "72", "PLACEFP": "00001", "NAME": "Adjuntas"}, box(70, 71, 0, 1))
        ],
    }
    with zipfile.ZipFile(path, "w") as archive:
        for number, (name, rows) in enumerate(editions.items()):
            inner = tmp_path / f"{number}.zip"
            with zipfile.ZipFile(inner, "w") as file:
                file.writestr("a.shp", geojson(rows))
            archive.write(inner, name)
    return path


def test_the_places_of_the_united_states_change_at_each_edition(american_file, monkeypatch):
    monkeypatch.setattr(
        census_places_outlines,
        "_EDITIONS",
        {
            year: (*edition[:2], "utf-8")
            for year, edition in census_places_outlines._EDITIONS.items()
        },
    )
    records = list(census_places_outlines.CensusPlacesProvider().read(american_file))
    # The slight difference in 2000 is only another drawing. Then the place grew, and was dissolved.
    assert said(records, "us/place/0653000") == [
        ("[1990-01-01, 2000-01-01)", 101, "Peñasco", "0653000"),
        ("[2000-01-01, 2010-01-01)", 101, "Peñasco", "0653000"),
        ("[2010-01-01, 2020-01-01)", 150, "Peñasco", "0653000"),
    ]
    parents = {record.territory: record.part_of for record in records}
    assert parents == {
        "us/place/0653000": (KnownTerritory(source="census-united-states-divisions", key="us/06"),),
        "us/place/7000100": (KnownTerritory(country="PLW"),),
        "us/place/7200001": (KnownTerritory(country="PRI"),),
    }


@pytest.fixture
def cities(sources, monkeypatch):  # noqa: F811
    """Two districts that had the same code in turn, and what is part of them."""
    france = KnownTerritory(country="FRA")
    departement, code = "fr/departement/1", {"insee-departement": "01"}
    districts = [
        division(departement, 1980, 2000, box(0, 5), level=2, codes=code, part_of=(france,)),
        division("fr/departement/2", 2000, None, box(0, 5), level=2, codes=code, part_of=(france,)),
    ]
    known = KnownTerritory(source="ign-france-divisions", key=departement)
    towns = [
        division("fr/commune/1", 1980, 2000, box(0, 2), level=3, part_of=(known,)),
        division(
            "fr/commune/2",
            1980,
            None,
            box(2, 4),
            level=3,
            part_of=(KnownTerritory(scheme="insee-departement", code="01"),),
        ),
    ]

    def fetch(provider, dataset, path):
        path.write_text("cities")
        return "f" * 64

    for name, records in (
        ("ign_divisions.IgnDivisions", districts),
        ("ign_communes.IgnCommunes", towns),
    ):
        provider = f"worldincontext.providers.{name}Provider"
        monkeypatch.setattr(f"{provider}.fetch", fetch)
        monkeypatch.setattr(f"{provider}.read", lambda *a, records=records: records)


@pytest.mark.django_db
def test_the_cities_are_part_of_what_was_there_at_that_time(cities):
    call_command("run_pipeline", "natural-earth", "ign-france-divisions", "ign-france-communes")
    # There are too many of them for one map.
    assert Perspective.objects.get(by_parent=True).key == "reference-level-3"
    shown = GeometryVersion.objects.filter(perspective__key="reference-level-3")
    assert shown.count() == 2

    def parents(day):
        parts = TerritoryRelation.objects.as_of(day).filter(
            type__key="part-of", perspective__key="reference-level-3"
        )
        return set(parts.values_list("subject__label", "object__label"))

    assert parents(date(1990, 1, 1)) == {
        ("fr/commune/1", "fr/departement/1"),
        ("fr/commune/2", "fr/departement/1"),
    }
    assert parents(date(2010, 1, 1)) == {("fr/commune/2", "fr/departement/2")}

    call_command("run_pipeline", "ign-france-communes")
    run = Run.objects.filter(pipeline__code="ign-france-communes").first()
    assert (run.created, run.updated, run.withdrawn) == (0, 0, 0)
