import json
import shutil
import zipfile
from datetime import date

import pytest
from data_bridge import Fact, Rejection
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import CommandError, call_command
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import CoverageRecord, Dataset, SourceRule
from django_geography_core.loading import CodeFact, ShapeFact
from django_geography_core.models import (
    GeometryVersion,
    Perspective,
    Territory,
    TerritoryName,
    TerritoryRelation,
)
from django_temporal_core import PartialDate, TemporalRange
from providerkit.helpers import get_providers

from worldincontext.borders.facts import UnusableShape, border_facts, clean_geometry, subtract
from worldincontext.borders.records import BorderRecord, OfficialOutline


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
    call_command("run_pipeline", *order)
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
    issue = Issue.objects.get()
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
    with pytest.raises(CommandError, match="import the borders of the world first"):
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


def test_providerkit_discovers_the_providers():
    names = {provider.name for provider in get_providers(lib_name="worldincontext")}
    assert names == {"natural_earth", "cliopatria", "wikidata", "ign"}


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
