"""The divisions of the countries, read from small files with the columns of the real ones."""

import json
import zipfile
from contextlib import contextmanager
from datetime import date

import pytest
from django.contrib.gis.gdal import DataSource
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import CommandError, call_command
from django_data_bridge.models import Run
from django_geography_core.models import (
    GeometryVersion,
    Territory,
    TerritoryCode,
    TerritoryName,
    TerritoryRelation,
)
from django_temporal_core import PartialDate, TemporalRange
from test_borders import box, sources  # noqa: F401

from worldincontext.geography.borders.records import BorderRecord, KnownTerritory
from worldincontext.providers import bkg_divisions, census_divisions, ign_divisions
from worldincontext.providers.simplify import simplify_together

_ALWAYS, _STILL = 11110101, 99991231


def surface(geometry):
    return GEOSGeometry(json.dumps(geometry), srid=4326)


def periods(records, territory):
    """What is said of a territory: (validity, area, name, codes, what it is part of)."""
    return [
        (
            str(record.valid),
            round(surface(record.geometry).area),
            next(iter(record.names.values()), None),
            next(iter(record.codes.values()), None),
            record.part_of,
        )
        for record in records
        if record.territory == territory
    ]


def geojson(rows, crs="EPSG:4326"):
    return json.dumps(
        {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": crs}},
            "features": [
                {"type": "Feature", "id": f"{n:04}", "properties": values, "geometry": geometry}
                for n, (values, geometry) in enumerate(rows)
            ],
        }
    )


def test_neighbours_keep_their_common_limit_when_it_is_simplified():
    wavy = [[5, 0], [5.1, 2], [4.9, 4], [5.1, 6], [4.9, 8], [5, 10]]
    west = {"type": "Polygon", "coordinates": [[[0, 0], *wavy, [0, 10], [0, 0]]]}
    # The other one starts elsewhere, and goes the other way.
    ring = [*wavy[2:], [10, 10], [10, 0], *wavy[:3]]
    east = {"type": "Polygon", "coordinates": [ring[::-1]]}
    one, other = simplify_together([surface(west), surface(east)], 0.5)
    assert (one.num_coords, other.num_coords) == (5, 5)
    assert one.intersection(other).area == 0
    assert one.union(other).area == pytest.approx(100)


def test_an_enclave_and_what_is_around_it_stay_together():
    inner = [[4, 4], [5, 3.95], [6, 4], [6, 6], [4, 6], [4, 4]]
    outer = box(0, 10)["coordinates"][0]
    around = {"type": "Polygon", "coordinates": [outer, inner[::-1]]}
    enclave = {"type": "Polygon", "coordinates": [[*inner[2:], *inner[1:3]]]}
    island = box(20, 20.1, 0, 0.1)
    shapes = [surface(shape) for shape in (around, enclave, island)]
    one, other, tiny = simplify_together(shapes, 0.5)
    assert other.num_coords == 5
    assert one.intersection(other).area == 0
    assert one.union(other).area == pytest.approx(100)
    assert tiny.equals(shapes[2])  # Rather than nothing at all.


@pytest.fixture
def german_file(tmp_path, monkeypatch):
    def row(vghid, land, part, first, last, key, name, system=1953, level=4):
        return {
            "VGHID": vghid,
            "VGHID2": land,
            "STG": part,
            "SNS": system,
            "SKZ": key,
            "GEN": name,
            "ADE": level,
            "BEG_INT": first,
            "END_INT": last,
        }

    def shape(west, east):
        return box(west * 1000, east * 1000, 0, 10_000)

    layers = {
        "vg_hist": [
            (row("A", "QBY", "DEU", _ALWAYS, 19521231, "18001", "Alt", 1950), shape(0, 4)),
            (row("A", "QBY", "DEU", 19530101, 19720630, "09001", "Alt"), shape(0, 4)),
            (row("B", "QBY", "DEU", _ALWAYS, 19720630, "09002", "Berg"), shape(4, 10)),
            # A reform: B joins A, which gets another name.
            (row("A", "QBY", "DEU", 19720701, _STILL, "09001", "Neu"), shape(0, 10)),
            # The part of a district that Belgium administers is not in Germany.
            (row("B", "QBY", "XBE", 19490401, 19580827, "09002", "Berg"), shape(-5, 0)),
            (row("C", "QSN", "DDR", 19491007, 19520724, "501", "Cala", 1949), shape(10, 20)),
            (row("C", "QQL", "DDR", 19520725, 19901002, "1301", "Cala", 1952), shape(10, 20)),
            (row("C", "QSN", "DEU", 19901003, _STILL, "14001", "Cala", 1990), shape(10, 20)),
            (row("D", "QBE", "XOB", 19481130, 19491006, "03002", "Berlin", 1946), shape(20, 21)),
        ],
        "vg_hist_nam": [
            (row("QBY", "QBY", "DEU", _ALWAYS, 19521231, "18", "Bayern", 1950, 2), None),
            (row("QBY", "QBY", "DEU", 19530101, _STILL, "09", "Bayern", 1953, 2), None),
            (row("QSN", "QSN", "DDR", 19491007, 19520724, "5", "Sachsen", 1949, 2), None),
            (row("QSN", "QSN", "DEU", 19901003, _STILL, "14", "Sachsen", 1990, 2), None),
            (row("QQL", "QQL", "DDR", 19520725, 19901002, "13", "Leipzig", 1952, 2), None),
            (row("QQB", "QQB", "XOB", 19481130, 19491006, "03", "Berlin (Ost)", 1946, 2), None),
        ],
    }

    @contextmanager
    def layer(path, member, name):
        file = tmp_path / f"{name}.json"
        file.write_text(geojson(layers[name], "urn:ogc:def:crs:EPSG::5243"))
        yield DataSource(file)[0]

    monkeypatch.setattr(bkg_divisions, "zipped_layer", layer)


WEST, EAST = KnownTerritory(wikidata="Q713750"), KnownTerritory(wikidata="Q16957")
GERMANY = KnownTerritory(country="DEU")


def test_the_reforms_of_germany_change_the_districts_and_not_the_land(german_file):
    records = list(bkg_divisions.BkgDivisionsProvider().read("a.zip"))
    said = [
        (valid, name, code, parent) for valid, _, name, code, parent in periods(records, "de/A")
    ]
    # The key only exists since 1953: before, another numbering was used.
    assert said == [
        ("[1111-01-01, 1953-01-01)", "Alt", None, ("de/QBY",)),
        ("[1953-01-01, 1972-07-01)", "Alt", "09001", ("de/QBY",)),
        ("[1972-07-01, ..)", "Neu", "09001", ("de/QBY",)),
    ]
    assert periods(records, "de/B")[-1][0].endswith("1972-07-01)")
    bavaria = [record for record in records if record.territory == "de/QBY"]
    assert len({json.dumps(record.geometry) for record in bavaria}) == 1
    assert {(record.level, record.type) for record in bavaria} == {(1, "land")}
    assert [record.part_of for record in bavaria] == [(), (WEST,), (WEST,), (GERMANY,)]


def test_the_laender_of_the_east_leave_their_place_to_the_bezirke(german_file):
    records = list(bkg_divisions.BkgDivisionsProvider().read("a.zip"))
    saxony = periods(records, "de/QSN")
    assert [(valid, code, parent) for valid, _, _, code, parent in saxony] == [
        ("[1949-10-07, 1952-07-25)", None, (EAST,)),
        ("[1990-10-03, ..)", "14", (GERMANY,)),
    ]
    ((valid, _, name, code, parent),) = periods(records, "de/QQL")
    assert (valid, name, code) == ("[1952-07-25, 1990-10-03)", "Leipzig", None)
    assert parent == (EAST,)
    parents = [parent for *_, (parent,) in periods(records, "de/C")]
    assert parents == ["de/QSN", "de/QQL", "de/QSN"]
    # East Berlin is apart as soon as the city is divided.
    assert periods(records, "de/QQB")[0][2] == "Berlin (Ost)"


@pytest.fixture
def american_file(tmp_path):
    """Each edition has all the counties that changed, side by side, and one that did not."""
    editions = census_divisions._EDITIONS
    path = tmp_path / "a.zip"
    changes = census_divisions._CHANGES
    renamed = census_divisions._RENAMED
    ends = {code: day for day, before, after in changes for code in before if code not in after}
    starts = {code: day for day, before, after in changes for code in after if code not in before}
    ends |= {old: day for day, old, _ in renamed}
    starts |= {new: day for day, _, new in renamed}
    codes = sorted({*census_divisions._changed(), *ends, *starts, "06001", "72001"})
    with zipfile.ZipFile(path, "w") as archive:

        def add(name, rows):
            inner = tmp_path / name
            with zipfile.ZipFile(inner, "w") as file:
                file.writestr(f"{name}.shp", geojson(rows))
            archive.write(inner, f"{name}.zip")

        add(
            "cb_2025_us_state_5m",
            [
                ({"STATEFP": "06", "NAME": "California"}, box(0, 1)),
                ({"STATEFP": "72", "NAME": "Puerto Rico"}, box(5, 6)),
            ],
        )
        for height, (day, name, _, (state, county)) in enumerate(editions, 1):
            rows = [
                (
                    {state: code[:2], county: code[2:], "NAMELSAD": f"County {code}"},
                    # The height tells the edition.
                    box(west, west + 1, 0, height),
                )
                for west, code in enumerate(codes)
                if starts.get(code, date.min) <= day < ends.get(code, date.max)
            ]
            add(name, [*rows, ({state: "26", county: None}, box(150, 151))])
    return path


def test_a_county_keeps_the_latest_outline_drawn_between_two_changes(american_file):
    records = list(census_divisions.CensusDivisionsProvider().read(american_file))

    def drawn(code):
        return [
            (str(record.valid), surface(record.geometry).extent[3])
            for record in records
            if record.territory == f"us/{code}"
        ]

    # The editions redraw it five times, but it never changed.
    assert drawn("06001") == [("[1990-01-01, ..)", 5)]
    # Broomfield was made from parts of Boulder, among others.
    assert drawn("08013") == [("[1990-01-01, 2001-11-15)", 2), ("[2001-11-15, ..)", 5)]
    assert drawn("08014") == [("[2001-11-15, ..)", 5)]
    assert drawn("09001") == [("[1990-01-01, 2022-06-06)", 4)]
    assert drawn("09110") == [("[2022-06-06, ..)", 5)]
    # The same county, under another name and code.
    assert [(v, name, code) for v, _, name, code, _ in periods(records, "us/12086")] == [
        ("[1990-01-01, 1997-07-22)", "Dade County", "12025"),
        ("[1997-07-22, ..)", "County 12086", "12086"),
    ]
    assert not periods(records, "us/12025")


def test_the_territories_of_the_united_states_are_already_known(american_file):
    records = list(census_divisions.CensusDivisionsProvider().read(american_file))
    puerto_rico = KnownTerritory(country="PRI")
    ((_, _, name, code, parent),) = periods(records, puerto_rico)
    assert (name, code, parent) == (None, "72", (KnownTerritory(country="USA"),))
    ((valid, *_, parent),) = periods(records, "us/72001")
    assert (valid, parent) == ("[2000-01-01, ..)", (puerto_rico,))


@pytest.fixture
def french_file(tmp_path):
    """Every department is a column. Each municipality is a line of the one it is now in."""
    codes = sorted({code for *_, codes, _ in ign_divisions.REGIONS for code in codes})
    column = {code: west for west, code in enumerate(codes)}
    content = {
        ign_divisions._DEPARTEMENTS: [
            {
                "properties": {"code_insee": code, "nom_officiel": f"Name of {code}"},
                "geometry": box(west, west + 1, 0, 40),
            }
            for code, west in column.items()
        ],
        ign_divisions._AUTHORITIES: [
            {
                "properties": {"code_insee": code, "nom_officiel": name},
                "geometry": box(column[first], column[last] + 1, 0, 40),
            }
            for code, name, first, last in (
                ("69M", "Métropole de Lyon", "69", "69"),
                ("6AE", "Collectivité européenne d'Alsace", "67", "68"),
                # It is already known as a department.
                ("974", "La Réunion", "974", "974"),
            )
        ],
    }

    def commune(layer, code, departement, line):
        properties = {"code_insee": code.partition("/")[0], "com_abs": code.partition("/")[2]}
        west = column[departement]
        shape = box(west, west + 1, line, line + 1)
        content.setdefault(layer, []).append({"properties": properties, "geometry": shape})

    lines = dict.fromkeys(codes, 0)
    for _, _, new, layer, communes in ign_divisions._TRANSFERS:
        if new:
            for code in communes:
                commune(layer, code, new, lines[new])
                lines[new] += 1
    for code in ign_divisions._SEINE_COMMUNES:
        commune(ign_divisions._COMMUNES, code, code[:2], lines[code[:2]])
        lines[code[:2]] += 1
    for west, code in enumerate(("97701", "97801"), 150):
        shape = box(west, west + 1, 0, 1)
        content[ign_divisions._REGISTRY] = [
            *content.get(ign_divisions._REGISTRY, []),
            {"properties": {"code_insee": code}, "geometry": shape},
        ]
    path = tmp_path / "a.json"
    path.write_text(json.dumps(content))
    return path


def test_the_municipalities_go_back_to_their_former_department(french_file):
    records = list(ign_divisions.IgnDivisionsProvider().read(french_file))

    def areas(code):
        return [(v, area) for v, area, *_ in periods(records, f"fr/departement/{code}")]

    # 23 municipalities left Isère for Rhône, then another one.
    assert areas("38") == [
        ("[1943-01-01, 1967-12-31)", 64),
        ("[1967-12-31, 1971-04-01)", 41),
        ("[1971-04-01, 1982-03-02)", 40),
        ("[1982-03-02, 2016-01-01)", 40),
        ("[2016-01-01, ..)", 40),
    ]
    assert areas("69")[0] == ("[1943-01-01, 1967-12-31)", 40 - 23 - 5 - 1)
    # The islands of the Antilles that became collectivities.
    assert [area for _, area in areas("971")] == [42, 42, 40]
    # The land is only moved: nothing is lost, and nothing is added.
    for day, total in ((date(1960, 1, 1), 100 * 40 + 2), (date(2020, 1, 1), 101 * 40)):
        on = [r for r in records if r.level == 2 and not r.perspective and _on(r, day)]
        assert sum(surface(r.geometry).area for r in on) == pytest.approx(total)


def _on(record, day):
    end = record.valid.end.earliest
    return record.valid.start.earliest <= day and (end is None or day < end)


def test_the_former_departments_and_regions_of_france(french_file):
    records = list(ign_divisions.IgnDivisionsProvider().read(french_file))
    france = KnownTerritory(country="FRA")
    ((valid, area, name, code, parent),) = periods(records, "fr/departement/75-seine")
    assert (valid, area) == ("[1943-01-01, 1968-01-01)", 40 + 79)
    assert (name, code, parent) == ("Seine", "75", (france,))
    assert periods(records, "fr/departement/75")[0][0].startswith("[1968-01-01")
    ((valid, area, *_),) = periods(records, "fr/departement/20")
    assert (valid, area) == ("[1943-01-01, 1976-01-01)", 80)
    # A name, then another: a department has a region only since 1982.
    said = [(v, name, parent) for v, _, name, _, parent in periods(records, "fr/departement/22")]
    assert said == [
        ("[1943-01-01, 1982-03-02)", "Côtes-du-Nord", (france,)),
        ("[1982-03-02, 1990-03-08)", "Côtes-du-Nord", ("fr/region/53",)),
        ("[1990-03-08, ..)", "Name of 22", ("fr/region/53",)),
    ]
    assert [(v, name) for v, _, name, *_ in periods(records, "fr/region/76")] == [
        ("[2016-01-01, 2016-09-29)", "Languedoc-Roussillon-Midi-Pyrénées"),
        ("[2016-09-29, ..)", "Occitanie"),
    ]
    assert periods(records, "fr/region/91")[-1][0] == "[1982-03-02, 2016-01-01)"


def test_the_authorities_that_are_no_department(french_file):
    records = list(ign_divisions.IgnDivisionsProvider().read(french_file))
    found = {r.territory: r for r in records if r.perspective}
    assert {(r.perspective, r.type) for r in found.values()} == {
        ("reference-authorities", "authority")
    }
    alsace, lyon = found.pop("fr/authority/6AE"), found.pop("fr/authority/69M")
    assert not found
    assert (str(alsace.valid), alsace.codes) == (
        "[2021-01-01, ..)",
        {"insee-collectivite": "6AE"},
    )
    assert lyon.names == {"fr": "Métropole de Lyon"}
    # Alsace covers two departments, that remain.
    last = {code: periods(records, f"fr/departement/{code}")[-1] for code in ("67", "68", "69")}
    assert ["fr/authority/6AE" in parent for *_, parent in last.values()] == [True, True, False]


def division(territory, start, end, geometry, level=1, **values):
    return BorderRecord(
        territory=territory,
        label=str(territory),
        level=level,
        type="region",
        valid=TemporalRange(
            PartialDate.day(date(start, 1, 1)),
            PartialDate.day(date(end, 1, 1)) if end else PartialDate.open(),
        ),
        geometry=geometry,
        **values,
    )


@pytest.fixture
def divisions(sources, monkeypatch):  # noqa: F811
    france, vatican = KnownTerritory(country="FRA"), KnownTerritory(country="VAT")
    records = [
        division("fr/1", 1982, 2016, box(0, 5), codes={"insee-region": "91"}, part_of=(france,)),
        division("fr/2", 1982, 2016, box(5, 10), codes={"insee-region": "73"}, part_of=(france,)),
        division("fr/3", 2016, None, box(0, 10), names={"fr": "Occitanie"}, part_of=(france,)),
        # As if it were a territory of France: it keeps its identity.
        division(vatican, 1982, None, box(40, 41), codes={"insee-region": "99"}),
    ]

    def fetch(provider, dataset, path):
        path.write_text("divisions")
        return "f" * 64

    provider = "worldincontext.providers.ign_divisions.IgnDivisionsProvider"
    monkeypatch.setattr(f"{provider}.fetch", fetch)
    monkeypatch.setattr(f"{provider}.read", lambda *a: records)


@pytest.mark.django_db
def test_each_level_has_its_own_map(divisions):
    call_command("run_pipeline", "natural-earth", "ign-france-divisions")

    def drawn(day, perspective):
        shapes = GeometryVersion.objects.as_of(day).filter(perspective__key=perspective)
        return set(shapes.values_list("territory__label", flat=True))

    assert drawn(date(2000, 1, 1), "reference-level-1") == {"fr/1", "fr/2", "Vatican"}
    assert drawn(date(2026, 1, 1), "reference-level-1") == {"fr/3", "Vatican"}
    assert drawn(date(2026, 1, 1), "reference") == {"France", "Germany", "Vatican"}
    # A territory that is also a country has both codes, and is not created again.
    vatican = Territory.objects.get(label="Vatican")
    codes = TerritoryCode.objects.current().filter(territory=vatican)
    assert {"VAT", "99"} <= set(codes.values_list("code", flat=True))
    assert TerritoryName.objects.filter(name="Occitanie", language="fr").exists()

    relations = TerritoryRelation.objects.current().filter(perspective__key="reference-level-1")
    parts = relations.filter(type__key="part-of", object__label="France")
    assert parts.count() == 3
    mergers = relations.filter(type__key="takes-over-land-of", subject__label="fr/3")
    assert set(mergers.values_list("object__label", flat=True)) == {"fr/1", "fr/2"}

    call_command("run_pipeline", "ign-france-divisions")
    run = Run.objects.filter(pipeline__code="ign-france-divisions").first()
    assert (run.created, run.updated, run.withdrawn) == (0, 0, 0)


@pytest.mark.django_db
def test_the_divisions_need_their_country(divisions):
    with pytest.raises(CommandError, match="Needs first: natural-earth"):
        call_command("run_pipeline", "ign-france-divisions")
