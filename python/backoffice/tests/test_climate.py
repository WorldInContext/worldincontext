"""The climate of the territories, from small grids with the form of the real ones."""

import json
import zipfile
from datetime import date
from decimal import Decimal

import netCDF4
import numpy as np
import pytest
import rasterio
import shapely
from data_bridge import Rejection
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.utils import timezone
from django_data_coverage.models import CoverageGap, CoveragePolicy, CoverageRecord, Dataset
from django_geography_core.models import GeometryVersion, Perspective, Territory
from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Observation
from django_temporal_core import PartialDate, TemporalRange
from rasterio.transform import from_origin

from worldincontext.nature.climate import pipelines
from worldincontext.nature.climate.grid import QUARTER_DEGREE, TWENTIETH_DEGREE, Grid, mean
from worldincontext.nature.climate.sea import Ocean
from worldincontext.nature.floods import pipelines as floods
from worldincontext.providers import aqueduct
from worldincontext.providers.climate_portal import (
    Layer,
    ObservedClimateProvider,
    ProjectedClimateProvider,
    SeaLevelProvider,
)

SMALL = Grid(1, -89.5, -179.5, 180, 360)


def weigh(grid, shape):
    return grid.weigh(grid.cut(shape))


# The grid


def test_a_shape_is_cut_along_the_cells():
    shape = shapely.Polygon([(0, 0), (3, 0), (3, 2.5), (0, 2.5)])
    pieces = {(row, column): shape for row, column, shape in SMALL.cut(shape)}
    assert set(pieces) == {(row, column) for row in (90, 91, 92) for column in (180, 181, 182)}
    assert pieces[90, 180] is None  # A whole cell.
    assert pieces[92, 180].area == pytest.approx(0.5)


def test_the_surface_of_an_irregular_shape_with_a_hole_is_kept():
    shape = shapely.Point(10.1, 45.3).buffer(6) - shapely.Point(11, 45).buffer(2)
    pieces = QUARTER_DEGREE.cut(shape)
    area = sum(0.25**2 if piece is None else piece.area for _, _, piece in pieces)
    assert area == pytest.approx(shape.area)


def test_a_small_place_has_the_figure_of_its_cell():
    cells, weights = weigh(QUARTER_DEGREE, shapely.Point(2.26, 48.74).buffer(0.01))
    assert [divmod(int(cell), 1440) for cell in cells] == [(555, 729)]
    assert weights.sum() > 0


def test_the_first_column_is_on_both_sides_of_the_180th_meridian():
    edges = shapely.MultiPolygon([shapely.box(-180, 0, -179.9, 0.1), shapely.box(179.9, 0, 180, 1)])
    cells, _ = weigh(QUARTER_DEGREE, edges)
    assert {int(cell) % 1440 for cell in cells} == {0}


def test_the_cells_far_from_the_equator_count_less():
    cells, weights = weigh(SMALL, shapely.box(0, 0, 1, 61))
    by_row = dict(zip(cells // 360, weights, strict=True))
    assert by_row[150] / by_row[90] == pytest.approx(np.cos(np.radians(60.5)), rel=1e-3)


def test_the_mean_needs_figures_for_half_of_the_surface():
    values = np.ma.masked_invalid([[1.0, 3.0, np.nan], [1.0, np.nan, np.nan]])
    found = mean(values, np.array([1.0, 1.0, 1.0]))
    assert found[0] == 2
    assert found[1] is np.ma.masked


# The files of the portal


def write_grid(path, variable, values, years=None):
    with netCDF4.Dataset(path, "w", format="NETCDF3_CLASSIC") as file:
        layers, rows, columns = values.shape
        for name, size in (("time", layers), ("lat", rows), ("lon", columns)):
            file.createDimension(name, size)
        time = file.createVariable("time", "f8", ("time",))
        time.units = "days since 1850-01-01 00:00:00"
        time[:] = [(date(year, 7, 1) - date(1850, 1, 1)).days for year in years or [2050] * layers]
        grid = file.createVariable(variable, "f4", ("time", "lat", "lon"), fill_value=1e20)
        grid[:] = values


def archive(path, *files):
    with zipfile.ZipFile(path, "w") as file:
        for name, content in files:
            file.writestr(name, content)
    return path


def test_the_years_are_read_from_the_file(tmp_path):
    values = np.zeros((2, 721, 1440), dtype="f4")
    values[1, 720, 0] = 12.5
    values[0, 0, 0] = np.nan
    write_grid(tmp_path / "a.nc", "timeseries-tas-annual-mean", values, [1950, 1951])
    path = archive(tmp_path / "data", ("a.nc", (tmp_path / "a.nc").read_bytes()))
    first, second = ObservedClimateProvider("tas").read(path)
    assert (first.first, first.last, second.first) == (1950, 1950, 1951)
    assert second.values[720, 0] == 12.5
    assert first.values[0, 0] is np.ma.masked


def test_the_period_of_a_projection_is_in_the_name_of_its_file(tmp_path):
    write_grid(tmp_path / "a.nc", "anomaly-tas-annual-mean", np.ones((1, 721, 1440)))
    content = (tmp_path / "a.nc").read_bytes()
    path = archive(tmp_path / "data", ("x_median_2080-2099.nc", content))
    (layer,) = ProjectedClimateProvider("tas").read(path)
    assert (layer.first, layer.last, layer.values.max()) == (2080, 2099, 1)


def test_another_grid_is_refused(tmp_path):
    write_grid(tmp_path / "a.nc", "climatology-msl-annual-mean", np.ones((1, 10, 10)))
    content = (tmp_path / "a.nc").read_bytes()
    path = archive(tmp_path / "data", ("ocean.geojson", "{}"), ("x_median_2050.nc", content))
    with pytest.raises(ValueError, match="The grid has changed"):
        list(SeaLevelProvider().read(path))


# The figures


@pytest.fixture
def draw(world_loaded):
    def draw(label, perspective, *versions):
        """``versions`` are (box, first day, last day or None)."""
        view, _ = Perspective.objects.get_or_create(key=perspective, defaults={"name": "x"})
        territory = Territory.objects.create(label=label)
        for box, start, end in versions:
            last = PartialDate.day(date.fromisoformat(end)) if end else PartialDate.open()
            GeometryVersion.objects.create(
                territory=territory,
                perspective=view,
                geometry=GEOSGeometry(shapely.to_wkt(shapely.box(*box)), srid=4326),
                valid=TemporalRange(PartialDate.day(date.fromisoformat(start)), last),
                source="test",
            )
        return territory

    return draw


def world(first, last, value):
    return Layer(first, last, np.ma.masked_array(np.full((721, 1440), value, dtype="f4")))


def run(monkeypatch, pipeline, records):
    provider = pipeline.provider
    monkeypatch.setattr(
        type(provider), "fetch", lambda *a, **k: "0" if a[2].write_text("any") else ""
    )
    monkeypatch.setattr(type(provider), "read", lambda self, path: iter(records))
    call_command("run_pipeline", pipeline.code)


def figures(territory):
    rows = Observation.objects.current().filter(series__subject__key=str(territory.pk))
    return {row.valid.start.earliest.year: row for row in rows.order_by("valid_from_earliest")}


def test_a_year_is_read_within_the_last_limits(monkeypatch, draw):
    # The west is colder than the east, and the empire lost the east in 2000.
    layers = [world(year, year, 5) for year in range(1990, 2022)]
    for layer in layers:
        layer.values[:, 800:] = 25
    empire = draw(
        "Empire", "reference",
        ((0, 40, 40, 50), "1900-01-01", "2000-01-01"), ((0, 40, 10, 50), "2000-01-01", None),
    )  # fmt: skip
    young = draw("Young", "reference", ((30, 40, 40, 50), "2000-01-01", None))
    region = draw("Region", "reference-level-1", ((0, 40, 5, 50), "1995-01-01", "2010-01-01"))
    city = draw("City", "reference-level-3", ((1, 41, 1.01, 41.01), "2015-01-01", None))
    run(monkeypatch, pipelines.Temperature(), layers)

    found = figures(empire)
    assert list(found) == list(range(1990, 2022))
    assert {row.value for row in found.values()} == {Decimal("5.00")}
    assert found[1990].status == "estimated"
    assert found[1990].valid == TemporalRange(date(1990, 1, 1), date(1991, 1, 1))
    assert list(figures(young)) == list(range(2000, 2022))
    assert list(figures(region)) == list(range(1995, 2010))
    # An average only, since a cell is larger than a city.
    ((year, normal),) = figures(city).items()
    assert (year, normal.valid.end.latest, normal.value) == (1991, date(2021, 1, 1), 5)

    display = IndicatorDisplay.objects.get(indicator__code="temperature")
    assert display.is_published
    assert display.limits == "-5 0 5 10 15 20 25"
    levels = CoverageRecord.objects.filter(domain="temperature").values_list(
        "subject_key", "granularity"
    )
    assert dict(levels) == {
        str(empire.pk): "country", str(young.pk): "country",
        str(region.pk): "division", str(city.pk): "city",
    }  # fmt: skip
    assert CoveragePolicy.objects.filter(domain="temperature").count() == 3


def test_a_choice_of_the_administrator_is_kept(monkeypatch, draw):
    draw("Country", "reference", ((0, 40, 10, 50), "1900-01-01", None))
    layers = [world(year, year, 5) for year in range(1991, 2021)]
    run(monkeypatch, pipelines.Temperature(), layers)
    IndicatorDisplay.objects.update(is_published=False, position=3)
    run(monkeypatch, pipelines.Temperature(), layers)
    display = IndicatorDisplay.objects.get(indicator__code="temperature")
    assert (display.is_published, display.position) == (False, 3)


def test_the_normal_needs_all_its_years():
    with pytest.raises(ValueError, match="Some years are missing"):
        list(pipelines.Temperature().facts([world(1991, 1991, 5)], None))


def test_a_projection_is_not_a_measure(monkeypatch, draw):
    country = draw("Country", "reference", ((0, 40, 10, 50), "1900-01-01", None))
    gone = draw("Gone", "reference", ((0, 40, 10, 50), "1900-01-01", "2000-01-01"))
    draw("City", "reference-level-3", ((1, 41, 1.01, 41.01), "2015-01-01", None))
    run(monkeypatch, pipelines.ProjectedWarming(), [world(2020, 2039, 1), world(2040, 2059, 2)])
    assert {year: row.value for year, row in figures(country).items()} == {2020: 1, 2040: 2}
    assert {row.status for row in figures(country).values()} == {"forecast"}
    assert not figures(gone)
    codes = Observation.objects.values_list("series__indicator__code", flat=True)
    assert set(codes) == {"projected-warming"}
    assert Observation.objects.count() == 2


def test_the_sea_only_rises_for_the_coasts(monkeypatch, draw):
    # The ocean is east of longitude 10, and the Caspian Sea does not count.
    seas = [shapely.box(10, 30, 20, 60), shapely.box(47, 37, 54, 47)]
    shape = shapely.geometry.mapping(shapely.MultiPolygon(seas))
    ocean = json.dumps({"features": [{"geometry": shape}]}).encode()
    levels = np.ma.masked_all((180, 360), dtype="f4")
    levels[130:140, 190] = 0.234
    coast = draw("Coast", "reference", ((0, 40, 10, 50), "1900-01-01", None))
    inland = draw("Inland", "reference", ((0, 40, 9, 50), "1900-01-01", None))
    caspian = draw("Caspian", "reference", ((40, 40, 47, 45), "1900-01-01", None))
    rising = draw("Rising", "reference", ((0, 52, 10, 58), "1900-01-01", None))
    records = [ocean, Layer(2050, 2050, levels)]
    run(monkeypatch, pipelines.SeaLevel(), records)
    (figure,) = figures(coast).values()
    assert (figure.value, figure.status) == (Decimal("0.23"), "forecast")
    assert not figures(inland) and not figures(caspian) and not figures(rising)
    said = [item for item in pipelines.SeaLevel().facts(records, None) if type(item) is Rejection]
    assert [item.key for item in said] == [f"{rising.pk}/sea"]


def test_the_sea_near_a_coast_stops_at_ten_kilometres():
    shape = shapely.geometry.mapping(shapely.box(10, 30, 20, 60))
    ocean = Ocean(json.dumps({"features": [{"geometry": shape}]}))
    pieces = list(ocean.along(shapely.box(0, 40, 10, 41)))
    assert {column for _, column, _ in pieces} == {190}
    assert sum(piece.area for *_, piece in pieces) == pytest.approx(0.1 * 1.2, abs=0.01)


def test_a_year_that_nobody_has_yet_is_not_missing(draw):
    today = timezone.localdate()
    known, unknown = (
        draw(label, "reference", ((0, 40, 10, 50), "1900-01-01", None)) for label in "ab"
    )
    IndicatorDefinition.objects.create(code="rain", name="Rain")
    first, last = date(today.year - 5, 1, 1), date(today.year - 1, 1, 1)
    Dataset.objects.create(code="new", name="New").replace_coverage(
        CoverageRecord(
            domain="rain", subject_kind="territory", subject_key=str(place.pk),
            granularity="country", stage="published", valid_from=first, valid_to=end,
        )
        for place, end in ((known, last), (unknown, date(today.year - 3, 1, 1)))
    )  # fmt: skip
    call_command("run_pipeline", "missing-data")
    gaps = CoverageGap.objects.filter(domain="rain").values_list("subject_key", flat=True)
    assert list(gaps) == [str(unknown.pk)]


def test_two_colours_meet_at_zero():
    # Otherwise a small warming would have the colour of a cooling.
    found = [value.statistic for value in vars(pipelines).values() if hasattr(value, "statistic")]
    two_sided = [statistic for statistic in found if statistic.low_color]
    assert len(two_sided) == 3
    assert all("0" in statistic.limits.split() for statistic in two_sided)


# The floods


def test_the_flooded_share_of_the_land_is_read_from_the_north(tmp_path, monkeypatch):
    # Two blocks by two: the source starts in the north, a layer in the south.
    monkeypatch.setattr(aqueduct, "_SHAPE", (12, 12))
    monkeypatch.setattr(aqueduct, "_LINES", 6)
    depth = np.zeros((12, 12), dtype="f4")
    depth[:6, :3] = 2  # Half of the north-west.
    depth[:6, 6:] = -9999  # The sea.
    depth[6:, :6] = 0.05  # Too little water to count.
    depth[6:9, 6:] = -9999
    depth[9:, 6:] = 0.1  # All the land that this block has.
    with rasterio.open(
        tmp_path / "a.tif", "w", driver="GTiff", width=12, height=12, count=1, dtype="float32",
        nodata=-9999, transform=from_origin(-180, 90, 1, 1),
    ) as file:  # fmt: skip
        file.write(depth, 1)
    path = archive(tmp_path / "data", ("2050.tif", (tmp_path / "a.tif").read_bytes()))
    (layer,) = floods.RiverFloods.provider.read(path)
    assert (layer.first, layer.last) == (2050, 2050)
    assert layer.values.tolist() == [[0, 100], [50, None]]

    monkeypatch.undo()
    with pytest.raises(ValueError, match="The grid has changed"):
        list(floods.RiverFloods.provider.read(path))


def test_a_flood_is_the_part_of_a_territory_under_water(monkeypatch, draw):
    share = np.ma.masked_array(np.zeros((3600, 7200), dtype="f4"))
    share[:, 3600:3700] = 100  # From longitude 0 to 5.
    country = draw("Country", "reference", ((0, 40, 10, 50), "1990-01-01", None))
    gone = draw("Gone", "reference", ((0, 40, 10, 50), "1900-01-01", "2000-01-01"))
    city = draw("City", "reference-level-3", ((1, 41, 1.01, 41.01), "2015-01-01", None))
    # 16 km by 21: too small for these maps.
    island = draw("Island", "reference", ((1, 41, 1.19, 41.19), "1900-01-01", None))
    run(monkeypatch, floods.RiverFloods(), [Layer(1980, 1980, share)])
    run(monkeypatch, floods.ProjectedCoastalFloods(), [Layer(2050, 2050, share)])
    found = figures(country)
    assert {year: (row.value, row.status) for year, row in found.items()} == {
        1980: (50, "estimated"),
        2050: (50, "forecast"),
    }
    assert not figures(gone) and not figures(city) and not figures(island)
    # The years after the reference are not missing.
    call_command("run_pipeline", "missing-data")
    assert not CoverageGap.objects.exists()
    assert Observation.objects.values("series__indicator").distinct().count() == 2


def test_the_cells_of_the_floods_cover_the_world():
    assert TWENTIETH_DEGREE.box(0, 3600, 0, 7200) == pytest.approx((-180, -90, 180, 90))
