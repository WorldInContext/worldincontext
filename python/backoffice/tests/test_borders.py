import json
import shutil
import zipfile
from datetime import date

import pytest
from data_bridge import Fact, Rejection
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import CommandError, call_command
from django_data_bridge.models import Issue, Run
from django_data_bridge.schedule import due_pipelines
from django_data_coverage.models import CoverageRecord, Dataset, SourceRule
from django_geography_core.loading import CodeFact, ShapeFact
from django_geography_core.models import (
    GeometryVersion,
    Perspective,
    Territory,
    TerritoryName,
    TerritoryRelation,
)
from django_indicators.models import IndicatorDefinition, Series, Subject, Unit
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source
from providerkit.helpers import get_providers

from worldincontext.geography.borders.facts import (
    UnusableShape,
    border_facts,
    clean_geometry,
    is_leftover,
    subtract,
)
from worldincontext.geography.borders.records import BorderRecord, OfficialOutline


def box(west, east, south=0, north=10):
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Polygon", "coordinates": [ring]}


def years(first, last):
    return TemporalRange(PartialDate.year(first), PartialDate.year(last + 1))


def record(territory="A", valid=None, geometry=None, **values):
    return BorderRecord(
        territory=territory,
        label=territory,
        valid=valid or years(1900, 1950),
        geometry=geometry or box(0, 10),
        type="polity",
        **values,
    )


def facts(records, kind=None, **options):
    found = list(border_facts(records, source="test", outlines="test", **options))
    return [f.payload for f in found if isinstance(f, Fact) and isinstance(f.payload, kind)]


def rejections(records):
    return [
        f for f in border_facts(records, source="test", outlines="test") if isinstance(f, Rejection)
    ]


def test_a_period_without_change_is_not_a_change():
    records = [
        record(valid=years(1900, 1909)),
        record(valid=years(1910, 1919)),
        record(valid=years(1920, 1929), geometry=box(0, 11)),
        record(valid=years(1940, 1949), geometry=box(0, 11)),
    ]
    found = [str(shape.valid) for shape in facts(records, ShapeFact)]
    assert found == ["[1900, 1920)", "[1920, 1930)", "[1940, 1950)"]


def test_each_source_only_speaks_for_its_period():
    records = [
        record("before", years(1800, 1810)),
        record("across", years(1890, 1910)),
        record("after", years(1960, 1970)),
    ]
    limits = {"since": date(1900, 1, 1), "until": date(1960, 1, 1)}
    (shape,) = facts(records, ShapeFact, **limits)
    assert (shape.territory, str(shape.valid)) == ("territory/across", "[1900-01-01, 1911)")
    (shape,) = facts([record(valid=years(1950, 1970))], ShapeFact, **limits)
    assert str(shape.valid) == "[1950, 1960-01-01)"


def test_a_code_for_two_territories_at_once_is_set_aside():
    def coded(territory, **values):
        return record(territory, codes={"wikidata": "Q1"}, **values)

    records = [coded("A"), coded("B")]
    assert facts(records, CodeFact) == []
    assert "also designates B" in rejections(records)[0].reason
    # A group and its main member often share a code: it goes to the member.
    records = [coded("A"), coded("(A)", is_group=True)]
    assert [code.territory for code in facts(records, CodeFact)] == ["territory/A"]
    # A code may pass from one territory to the next, even during an uncertain year.
    records = [coded("A", valid=years(1900, 1909)), coded("B", valid=years(1910, 1920))]
    assert len(facts(records, CodeFact)) == 2
    records = [coded("A", valid=years(1900, 1910)), coded("B", valid=years(1909, 1920))]
    assert facts(records, CodeFact) == []


def test_outlines_are_repaired_only_if_it_does_not_change_them():
    spike = box(0, 10)
    spike["coordinates"][0][2:2] = [[10, 5], [12, 5], [10, 5]]
    repaired = GEOSGeometry(memoryview(clean_geometry(spike)))
    assert repaired.valid
    assert repaired.area == pytest.approx(100)
    bow_tie = {"type": "Polygon", "coordinates": [[[0, 0], [9, 9], [9, 0], [0, 9], [0, 0]]]}
    beyond = box(170, 200)
    flat = {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}
    for broken in (bow_tie, beyond, flat, None, {"type": "Polygon"}):
        with pytest.raises(UnusableShape):
            clean_geometry(broken)
    (rejected,) = rejections([record(geometry=bow_tie)])
    assert rejected.key == "shape/A/1900"


def polity(name, first, last, geometry, **values):
    properties = {
        "Name": name,
        "FromYear": first,
        "ToYear": last,
        "Type": "POLITY",
        "Wikidata": "",
        "MemberOf": "",
    }
    return {"type": "Feature", "properties": properties | values, "geometry": geometry}


def country(code, name, geometry, **values):
    from worldincontext.providers.natural_earth import _LANGUAGES

    properties = {f"NAME_{suffix}": None for suffix in _LANGUAGES.values()}
    properties |= {"ADM0_A3": code, "ADMIN": name, "NAME_EN": name, "ISO_A3": code}
    properties |= {"ISO_A3_EH": code, "TYPE": "Sovereign country", "WIKIDATAID": ""}
    return {"type": "Feature", "properties": properties | values, "geometry": geometry}


@pytest.fixture
def sources(tmp_path, settings, monkeypatch):
    """Small files with the columns of the real ones: no test uses the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    files = {
        "natural_earth": [
            country("DEU", "Germany", box(10, 30), NAME_FR="Allemagne", WIKIDATAID="Q183"),
            country("FRA", "France", box(0, 10), NAME_FR="France", WIKIDATAID="Q142",
                    ISO_A3="-99"),
            country("VAT", "Vatican", box(40, 41), WIKIDATAID="Q237"),
        ],
        "cliopatria": [
            polity("Older", -300, -1, box(0, 10)),
            polity("Rome", -27, 200, box(0, 30)),
            polity("West", 1950, 1990, box(10, 20), Wikidata="Q713750"),
            polity("East", 1950, 1990, box(20, 30), Wikidata="Q16957"),
            polity("Reunited", 1991, 2024, box(10, 30), Wikidata="Q183"),
            polity("French Fifth Republic", 1958, 2024, box(0, 10), Wikidata="Q200686",
                   MemberOf="(Empire)"),
            polity("(Empire)", 1958, 1962, box(0, 60)),
        ],
    }  # fmt: skip

    def fake_download(url, path, sha256=""):
        name = "cliopatria" if "cliopatria" in url else "natural_earth"
        plain = tmp_path / f"{name}.geojson"
        plain.write_text(json.dumps({"type": "FeatureCollection", "features": files[name]}))
        if name == "cliopatria":
            with zipfile.ZipFile(path, "w") as archive:
                archive.write(plain, "a.geojson")
        else:
            shutil.copy(plain, path)
        # As if each content was the one expected.
        return f"{hash(plain.read_text()):x}".strip("-").zfill(64)

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    monkeypatch.setattr("data_bridge.DataProvider._get_config_or_env", lambda *a, **k: None)
    for provider in ("natural_earth.NaturalEarth", "cliopatria.Cliopatria"):
        monkeypatch.setattr(f"worldincontext.providers.{provider}Provider.dataset_sha256", "")
    return files


def world(day, perspective="reference"):
    shapes = GeometryVersion.objects.as_of(day).filter(perspective__key=perspective)
    return set(shapes.with_certainty(day).values_list("territory__label", "certainly_valid"))


@pytest.mark.django_db
@pytest.mark.parametrize(
    "order", [["natural-earth", "cliopatria"], ["cliopatria", "natural-earth"]]
)
def test_the_map_at_any_date(sources, order):
    for code in order:
        call_command("run_pipeline", code)
    # The same state in both sources is one territory, whatever the order of the imports.
    assert Territory.objects.count() == 7
    germany = TerritoryName.objects.get(name="Allemagne").territory
    assert set(germany.names.values_list("name", flat=True)) == {
        "Allemagne", "Germany", "Reunited",
    }  # fmt: skip

    def drawn(day):
        return len(world(day))

    assert [drawn(date(year, 6, 1)) for year in (1, 100, 1000, 1980, 2020, 2026)] == [
        1, 1, 0, 3, 2, 3,
    ]  # fmt: skip
    # Nobody knows from this source on which day of 1991 the change happened.
    assert {sure for _, sure in world(date(1991, 6, 1))} == {True, False}
    # The sources take turns on an exact day, without an overlap.
    assert all(sure for _, sure in world(date(2025, 1, 1)))
    assert world(date(1960, 6, 1), "reference-groups") == {("(Empire)", True)}

    relations = TerritoryRelation.objects.current().values_list(
        "subject__label", "type__key", "object__label"
    )
    after, land = germany.label, "takes-over-land-of"
    assert {r for r in relations if r[1] == land} == {(after, land, "West"), (after, land, "East")}
    assert [r[2] for r in relations if r[1] == "part-of"] == ["(Empire)"]


@pytest.mark.django_db
def test_what_cannot_be_recorded_is_listed(sources):
    call_command("run_pipeline", "cliopatria")
    issue = Issue.objects.get(run__pipeline__code="cliopatria")
    assert issue.key == "shape/Older/-300"
    assert "before year 1" in issue.reason


@pytest.mark.django_db
def test_the_credits_follow_the_data(sources):
    call_command("run_pipeline", "natural-earth", "cliopatria")
    assert "CC BY 4.0" in Perspective.objects.get(key="reference").description
    rome = GeometryVersion.objects.get(territory__label="Rome", perspective__key="reference")
    assert "Cliopatria 0.2.1" in rome.source
    dataset = Dataset.objects.get(code="cliopatria")
    assert dataset.license == "CC BY 4.0"
    covered = CoverageRecord.objects.get(dataset=dataset, subject_key=str(rome.territory_id))
    assert (covered.valid_from, covered.valid_to) == (date(1, 1, 1), date(201, 1, 1))


@pytest.mark.django_db
def test_a_new_edition_only_revises_what_moved(sources):
    call_command("run_pipeline", "natural-earth", "cliopatria")
    versions = GeometryVersion.objects.count()
    sources["cliopatria"][1]["geometry"] = box(0, 31)
    call_command("run_pipeline", "cliopatria")
    run = Run.objects.filter(pipeline__code="cliopatria").first()
    assert (run.created, run.updated, run.withdrawn) == (0, 1, 0)
    assert GeometryVersion.objects.count() == versions + 2  # In the source and on the map.
    takeovers = Run.objects.filter(pipeline__code="border-takeovers").first()
    assert (takeovers.created, takeovers.updated, takeovers.withdrawn) == (0, 0, 0)

    del sources["cliopatria"][2:]
    with pytest.raises(CommandError, match="no longer in the source"):
        call_command("run_pipeline", "cliopatria")
    assert len(world(date(1980, 6, 1))) == 3


def test_what_a_better_source_leaves_to_the_others():
    def left(*periods):
        return [str(valid) for valid in subtract(years(1900, 1949), periods)]

    assert left() == ["[1900, 1950)"]
    assert left(years(1910, 1919), years(1930, 1960)) == ["[1900, 1910)", "[1920, 1930)"]
    assert left(TemporalRange(PartialDate.year(1890), PartialDate.open())) == []
    assert left(years(1950, 1960)) == ["[1900, 1950)"]


@pytest.fixture
def france(sources, monkeypatch):
    """The IGN gives France in two regions, wider than in Natural Earth from 2026."""
    outlines = [
        OfficialOutline(
            country="FRA",
            valid=TemporalRange(PartialDate.day(date(2026, 1, 1)), PartialDate.open()),
            parts=(box(0, 5), box(5, 12)),
        )
    ]

    def fetch(provider, dataset, path):
        path.write_text("regions")
        return "f" * 64

    monkeypatch.setattr("worldincontext.providers.ign.IgnProvider.fetch", fetch)
    monkeypatch.setattr("worldincontext.providers.ign.IgnProvider.read", lambda *a: outlines)
    return outlines


@pytest.mark.django_db
def test_the_administration_of_a_country_comes_first(france):
    def outline(day, perspective="reference"):
        shape = GeometryVersion.objects.as_of(day).get(
            perspective__key=perspective, territory__codes__code="FRA"
        )
        return shape.source.split(",")[0], shape.geometry.area

    call_command("run_pipeline", "natural-earth", "cliopatria", "ign-france")
    assert outline(date(2025, 6, 1)) == ("Natural Earth 5.1.2", 100)
    assert outline(date(2026, 6, 1)) == ("IGN", 120)
    # Each source can still be seen on its own.
    assert outline(date(2026, 6, 1), "natural-earth") == ("Natural Earth 5.1.2", 100)
    # Another country keeps the source of the whole world.
    germany = GeometryVersion.objects.as_of(date(2026, 6, 1)).get(
        perspective__key="reference", territory__codes__code="DEU"
    )
    assert "Natural Earth" in germany.source

    # The order belongs to the administrators: an import does not restore it.
    SourceRule.objects.filter(dataset__code="ign-france").update(position=5)
    call_command("run_pipeline", "ign-france")
    assert outline(date(2026, 6, 1)) == ("Natural Earth 5.1.2", 100)


@pytest.mark.django_db
def test_an_official_source_needs_to_know_the_country(france):
    with pytest.raises(CommandError, match="Needs first: natural-earth"):
        call_command("run_pipeline", "ign-france")


def test_the_editions_of_ign_follow_each_other(tmp_path, monkeypatch):
    from worldincontext.providers.ign import IgnProvider

    def answer(url, path):
        region = {"id": "region.1", "geometry": box(0, 1 if "2025" in url else 2)}
        path.write_text(json.dumps({"timeStamp": str(object()), "features": [region]}))

    monkeypatch.setattr("worldincontext.providers.ign.download", answer)
    provider, path = IgnProvider(), tmp_path / "a"
    digests = {provider.fetch(provider.describe(), path) for _ in range(2)}
    assert len(digests) == 1  # The time of the request is not kept.
    first, second = provider.read(path)
    assert [str(first.valid.start), str(first.valid.end)] == ["2025-01-01", "2026-01-01"]
    assert second.valid.end == PartialDate.open()
    assert second.parts == (box(0, 2),)


def test_years_leave_nothing_once_the_day_is_known():
    day, year = PartialDate.day, PartialDate.year
    assert is_leftover(TemporalRange(day(date(1990, 10, 3)), year(1991)))
    assert is_leftover(TemporalRange(year(1949), day(date(1949, 10, 7))))
    assert not is_leftover(TemporalRange(day(date(1990, 10, 3)), year(1992)))
    assert not is_leftover(TemporalRange(day(date(1990, 10, 3)), day(date(1991, 1, 1))))
    assert not is_leftover(TemporalRange(day(date(1990, 10, 3)), PartialDate.open()))


def official(monkeypatch, provider, outlines):
    def fetch(provider, dataset, path):
        path.write_text("outlines")
        return "e" * 64

    monkeypatch.setattr(f"worldincontext.providers.{provider}.fetch", fetch)
    monkeypatch.setattr(f"worldincontext.providers.{provider}.read", lambda *a: outlines)


def days(first, following=None):
    end = PartialDate.day(following) if following else PartialDate.open()
    return TemporalRange(PartialDate.day(first), end)


@pytest.mark.django_db
def test_a_state_that_ended_gets_its_official_days(sources, monkeypatch):
    divided, united = date(1949, 10, 7), date(1990, 10, 3)
    west, east = box(10, 20), box(20, 30)
    outlines = [
        OfficialOutline(wikidata="Q713750", valid=days(divided, united), parts=(west,)),
        OfficialOutline(wikidata="Q16957", valid=days(divided, united), parts=(east,)),
        OfficialOutline(country="DEU", valid=days(united), parts=(west, east)),
    ]
    official(monkeypatch, "bkg.BkgProvider", outlines)
    call_command("run_pipeline", "natural-earth", "cliopatria", "bkg-germany")
    germany = Territory.objects.get(codes__code="DEU")
    around = {(label, True) for label in ("West", "East", "French Fifth Republic", "France")}
    assert len(world(date(1990, 10, 2))) == 3
    assert world(date(1990, 10, 2)) <= around
    assert {label for label, _ in world(united)} & {"West", "East"} == set()
    assert (germany.label, True) in world(united)
    # The only source with exact days: nothing is left of the years of the other one.
    assert GeometryVersion.objects.current().filter(
        perspective__key="reference", territory__label__in=["West", "East", germany.label]
    ).count() == 3  # fmt: skip
    names = TerritoryName.objects.as_of(united).filter(territory=germany)
    assert set(names.values_list("name", flat=True)) == {"Reunited", "Allemagne"}
    west_name = TerritoryName.objects.as_of(date(1949, 12, 1)).get(territory__label="West")
    assert west_name.name == "West"
    takeovers = TerritoryRelation.objects.current().filter(type__key="takes-over-land-of")
    found = takeovers.filter(subject=germany)
    assert {(t.object.label, str(t.valid.start)) for t in found} == {
        ("West", "1990-10-03"),
        ("East", "1990-10-03"),
    }
    assert SourceRule.objects.filter(dataset__code="bkg-germany").count() == 3

    call_command("run_pipeline", "bkg-germany")
    run = Run.objects.filter(pipeline__code="bkg-germany").first()
    assert (run.created, run.updated, run.withdrawn) == (0, 0, 0)


@pytest.mark.django_db
def test_a_new_source_is_not_an_event(sources, monkeypatch):
    """Cliopatria draws Puerto Rico with the United States, and does not know it otherwise."""
    sources["cliopatria"].append(polity("USA", 1967, 2024, box(-100, -60), Wikidata="Q30"))
    sources["natural_earth"] += [
        country("USA", "United States", box(-100, -70), WIKIDATAID="Q30"),
        country("PRI", "Puerto Rico", box(-65, -60), WIKIDATAID="Q1183"),
    ]
    since = date(1990, 1, 1)
    outlines = [
        OfficialOutline(country="USA", valid=days(since), parts=(box(-100, -70),)),
        OfficialOutline(country="PRI", valid=days(since), parts=(box(-65, -60),)),
    ]
    official(monkeypatch, "census_borders.CensusBordersProvider", outlines)
    call_command("run_pipeline", "natural-earth", "cliopatria", "census-united-states")
    assert ("Puerto Rico", True) not in world(date(1989, 12, 31))
    assert ("Puerto Rico", True) in world(since)
    name = TerritoryName.objects.as_of(since).get(territory__label="Puerto Rico")
    assert name.name == "Puerto Rico"
    takeovers = TerritoryRelation.objects.current().filter(type__key="takes-over-land-of")
    assert not takeovers.filter(subject__label="Puerto Rico").exists()


@pytest.mark.django_db
def test_a_state_drawn_inside_another_is_restored_with_its_justification(sources, monkeypatch):
    island = {"type": "Polygon", "coordinates": box(80, 80.05, 0, 0.05)["coordinates"]}
    # The great power also covers a thin strip beyond the border of the state.
    covering = {
        "type": "MultiPolygon",
        "coordinates": [box(39.9999, 60)["coordinates"], island["coordinates"]],
    }
    apart = {**covering, "coordinates": [box(50, 60)["coordinates"], island["coordinates"]]}
    sources["cliopatria"] += [
        polity("Czechoslovakia", 1947, 1968, box(40, 50), Wikidata="Q33946"),
        polity("Czechoslovakia", 1991, 1991, box(40, 50), Wikidata="Q33946"),
        polity("USSR", 1950, 1968, apart, Wikidata="Q15180"),
        polity("USSR", 1969, 1990, covering, Wikidata="Q15180"),
        polity("USSR", 1991, 1991, apart, Wikidata="Q15180"),
    ]
    call_command("run_pipeline", "natural-earth", "cliopatria")

    def shape(label, day, perspective="reference"):
        shapes = GeometryVersion.objects.as_of(day).filter(perspective__key=perspective)
        return shapes.get(territory__label=label)

    during = date(1980, 6, 1)
    state, power = shape("Czechoslovakia", during), shape("USSR", during)
    assert state.geometry.area == pytest.approx(100)
    # Its land is taken from the other one, without the strip and with the island.
    assert power.geometry.area == pytest.approx(100.0025)
    for corrected in (state, power):
        assert corrected.source.startswith("WorldInContext correction, Czechoslovakia 1969-1991")
        assert "https://research.un.org/" in corrected.source
    # The source is still there as it is, and the other years do not change.
    assert shape("USSR", during, "cliopatria").geometry.area > 200
    assert shape("USSR", date(1960, 6, 1)).source.startswith("Cliopatria")
    names = TerritoryName.objects.as_of(during).filter(territory=state.territory)
    assert names.get().name == "Czechoslovakia"
    # It did not disappear in 1969, so nobody took it over.
    relations = TerritoryRelation.objects.current().filter(type__key="takes-over-land-of")
    assert not relations.filter(object=state.territory).exists()
    # The corrections that match nothing in this small source are listed.
    reasons = Issue.objects.filter(run__pipeline__code="border-corrections")
    assert reasons.count() == 2
    assert all("review this correction" in issue.reason for issue in reasons)

    # Once the source draws the state again, the correction steps aside.
    del sources["cliopatria"][-5:]
    sources["cliopatria"] += [
        polity("Czechoslovakia", 1947, 1991, box(40, 50), Wikidata="Q33946"),
        polity("USSR", 1950, 1991, apart, Wikidata="Q15180"),
    ]
    call_command("run_pipeline", "cliopatria", allow_withdrawals=True)
    assert shape("Czechoslovakia", during).source.startswith("Cliopatria")
    assert shape("USSR", during).source.startswith("Cliopatria")


def zipped(path, member, features, crs):
    """GDAL recognises a format by its content: GeoJSON is enough to read these files."""
    content = {
        "type": "FeatureCollection",
        "name": "vg_hist",
        "crs": {"type": "name", "properties": {"name": crs}},
        "features": [
            {"type": "Feature", "properties": properties, "geometry": geometry}
            for properties, geometry in features
        ],
    }
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, json.dumps(content))
    return path


def test_the_reforms_of_districts_do_not_move_the_border_of_germany(tmp_path):
    from worldincontext.providers.bkg import BkgProvider

    def district(part, first, last, west, east):
        values = {"STG": part, "BEG_INT": first, "END_INT": last}
        return values, box(west * 1000, east * 1000, 0, 10_000)

    always, still = 11110101, 99991231
    path = zipped(
        tmp_path / "a.zip",
        "vg-hist/vg-hist.gpkg",
        [
            district("DEU", always, 19690630, 0, 10),
            # A reform: the same land in two districts.
            district("DEU", 19690701, still, 0, 4),
            district("DEU", 19690701, still, 4, 10),
            district("XWB", always, 19901002, 30, 31),
            district("DEU", 19901003, still, 30, 31),
            # The Saar comes back in 1957.
            district("XSL", always, 19561231, -10, 0),
            district("DEU", 19570101, still, -10, 0),
            district("DEU", always, 19491006, 20, 30),
            district("DDR", 19491007, 19901002, 20, 30),
            district("DEU", 19901003, still, 20, 30),
        ],
        "urn:ogc:def:crs:EPSG::5243",
    )
    found = [
        (outline.wikidata or outline.country, str(outline.valid))
        for outline in BkgProvider().read(path)
    ]
    assert found == [
        ("Q713750", "[1949-10-07, 1957-01-01)"),
        ("Q713750", "[1957-01-01, 1990-10-03)"),
        ("Q16957", "[1949-10-07, 1990-10-03)"),
        ("DEU", "[1990-10-03, ..)"),
    ]


def test_the_territories_of_the_united_states_are_apart(tmp_path):
    from worldincontext.providers.census_borders import CensusBordersProvider

    states = [
        ({"STATEFP": code}, box(west, west + 1)) for code, west in (("06", 0), ("11", 1), ("72", 5))
    ]
    path = zipped(tmp_path / "a.zip", "cb_2025_us_state_5m.shp", states, "EPSG:4269")
    outlines = {outline.country: outline for outline in CensusBordersProvider().read(path)}
    assert {code: len(outline.parts) for code, outline in outlines.items()} == {"USA": 2, "PRI": 1}
    assert str(outlines["USA"].valid) == "[1990-01-01, ..)"


def test_providerkit_discovers_the_providers():
    names = {provider.name for provider in get_providers(lib_name="worldincontext")}
    assert names >= {"natural_earth", "cliopatria", "wikidata", "ign", "bkg", "census_borders"}
    assert names >= {"ign_divisions", "bkg_divisions", "census_divisions"}


def test_france_and_norway_have_an_iso_code_but_dependencies_do_not_borrow_one(tmp_path):
    from worldincontext.providers.natural_earth import NaturalEarthProvider

    rows = [
        country("FRA", "France", None, ISO_A3="-99"),
        country("AUS", "Australia", None),
        country("ATC", "Ashmore", None, ISO_A3="-99", ISO_A3_EH="AUS"),
    ]
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": rows}))
    codes = [r.codes["iso-3166-1-alpha-3"] for r in NaturalEarthProvider().read(path)]
    assert codes == ["FRA", "AUS", ""]


def test_present_states_get_their_own_wikidata_item(tmp_path):
    from worldincontext.providers.cliopatria import CliopatriaProvider

    rows = [
        polity("Denmark", 1945, 2024, None, Wikidata="Q350186"),  # A king of the 14th century.
        polity("Kingdom of Great Britain", 1709, 1756, None, Wikidata="Q23666"),
        polity("Kingdom of Great Britain", 1820, 1839, None, Wikidata="Q23666"),
    ]
    path = tmp_path / "a.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": rows}))
    items = [record.codes["wikidata"] for record in CliopatriaProvider().read(path)]
    assert items == ["Q35", "Q23666", "Q145"]


@pytest.mark.django_db
def test_a_state_stays_the_same_when_its_regime_changes(sources):
    sources["cliopatria"] += [
        polity("Republic of Brazil", 1987, 2024, box(-60, -50), Wikidata="Q155"),
        polity("Federated Republic of Brazil", 1967, 1986, box(-60, -50), Wikidata="Q155"),
        polity("Zaire", 1973, 1995, box(-20, -10), Wikidata="Q6500954"),
        polity("Democratic Republic of the Congo", 1996, 2024, box(-20, -10), Wikidata="Q974"),
        # Before the years checked by hand, the name may designate something else.
        polity("Kingdom of Spain", 1640, 1700, box(-40, -30), Wikidata="Q29"),
        polity("Francoist Spain", 1700, 1710, box(-40, -30), Wikidata="Q13474305"),
    ]
    sources["natural_earth"].append(
        country("COD", "Congo", box(-20, -10), WIKIDATAID="Q974", NAME_FR="RDC")
    )
    call_command("run_pipeline", "natural-earth", "cliopatria")
    during = date(1980, 6, 1)
    assert ("Republic of Brazil", True) in world(during)
    names = TerritoryName.objects.as_of(during).filter(language="en")
    congo = Territory.objects.get(codes__code="COD")
    assert names.get(territory=congo).name == "Zaire"
    assert names.get(territory__label="Republic of Brazil").name == "Federated Republic of Brazil"
    relations = TerritoryRelation.objects.current().filter(type__key="takes-over-land-of")
    assert not relations.filter(subject__label__in=[congo.label, "Republic of Brazil"]).exists()
    assert ("Francoist Spain", True) in world(date(1705, 6, 1))


@pytest.mark.django_db
def test_an_existing_database_learns_that_a_regime_is_not_a_state(sources, monkeypatch):
    sources["cliopatria"] += [
        polity("Zaire", 1973, 1995, box(-20, -10), Wikidata="Q6500954"),
        polity("Democratic Republic of the Congo", 1996, 2024, box(-20, -10), Wikidata="Q974"),
    ]
    sources["natural_earth"].append(country("COD", "Congo", box(-20, -10), WIKIDATAID="Q974"))
    with monkeypatch.context() as before:
        before.setattr("worldincontext.providers.cliopatria.EARLIER_NAMES", {})
        before.setattr("worldincontext.geography.borders.pipelines.EARLIER_NAMES", {})
        before.setattr("worldincontext.geography.borders.pipelines.HistoricalBorders.revision", 1)
        call_command("run_pipeline", "natural-earth", "cliopatria")
    zaire = Territory.objects.get(label="Zaire")
    congo = Territory.objects.get(codes__code="COD")
    # Typed in by hand, among them one that the state already has.
    indicator = IndicatorDefinition.objects.create(code="gdp", name="GDP")
    unit = Unit.objects.create(code="usd", name="Dollars")
    source = Source.objects.create(code="book", name="A book", publisher="Someone")
    subjects = [
        Subject.objects.create(kind="territory", key=str(one.pk), label=one.label)
        for one in (zaire, congo)
    ]
    for subject, population in zip([subjects[0], *subjects], ["", "all", "all"], strict=True):
        Series.objects.create(
            indicator=indicator, subject=subject, source=source, unit=unit, population=population
        )
    dataset = Dataset.objects.get(code="cliopatria")
    rule = {"dataset": dataset, "domain": "gdp", "subject_kind": "territory"}
    SourceRule.objects.create(**rule, subject_key=str(zaire.pk), authority="official")

    # The real source loses 2% of its facts: here, the few of Zaire weigh more.
    monkeypatch.setattr(
        "worldincontext.geography.borders.pipelines.HistoricalBorders.max_withdrawn_share", 1
    )
    assert "cliopatria" in due_pipelines()
    call_command("run_pipeline", "cliopatria")
    assert "cliopatria" not in due_pipelines()
    shapes = GeometryVersion.objects.as_of(date(1980, 6, 1)).filter(perspective__key="reference")
    assert shapes.filter(territory=congo).exists()
    assert not shapes.filter(territory=zaire).exists()
    # What it was is still known.
    assert GeometryVersion.objects.filter(territory=zaire).exists()
    assert set(subjects[1].series.values_list("population", flat=True)) == {"", "all"}
    # The state already had this one: nothing is lost, and nothing is chosen.
    assert subjects[0].series.get().population == "all"
    assert SourceRule.objects.get(**rule).subject_key == str(congo.pk)
