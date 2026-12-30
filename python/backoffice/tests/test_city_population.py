"""The population of the cities, from small files with the form of the real ones."""

import zipfile
from datetime import date

import pytest
from data_bridge import Rejection
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.utils import timezone
from django_data_bridge.models import Issue, PipelineState
from django_data_coverage.models import CoverageRecord
from django_geography_core.models import GeometryVersion, Perspective
from django_indicators.models import Observation
from django_temporal_core import PartialDate, TemporalRange
from test_division_population import add_code, archive, summary, workbook  # noqa: F401

from worldincontext.geography.borders.setup import LEVELS
from worldincontext.providers.census_places_population import CensusPlacesPopulationProvider
from worldincontext.providers.destatis_gemeinden import DestatisGemeindenProvider
from worldincontext.providers.insee_communes import InseeCommunesProvider


def melodi(*figures):
    """``figures`` are (code, kind of place, measure, year, value)."""
    data = ['"GEO";"GEO_OBJECT";"FREQ";"POPREF_MEASURE";"TIME_PERIOD";"OBS_VALUE"']
    data += [f'"{c}";"{kind}";"A";"{measure}";{y};{v}' for c, kind, measure, y, v in figures]
    names = '"COD_VAR";"LIB_VAR";"COD_MOD";"LIB_MOD";"GEO_OBJECT"\n'
    names += '"GEO";"Géographie";"01";"Ain";"DEP"\n"GEO";"Géographie";"49018";"Baugé";"COM"\n'
    return {
        "DS_POPULATIONS_HISTORIQUES_data.csv": "\n".join(data),
        "DS_POPULATIONS_HISTORIQUES_metadata.csv": names,
    }


def test_the_censuses_of_the_municipalities_have_their_real_day(tmp_path):
    files = melodi(
        ("49018", "COM", "PSDC", 1975, 6000),
        ("49018", "COM", "PMUN", 2025, 11000),
        ("55039", "COM", "PMUN", 2025, 0),
        ("49018", "COM", "PMUN", 2024, "?"),
        ("49018", "COM", "OTHER", 2023, 5),
        ("75101", "ARM", "PMUN", 2025, 15000),
        ("49", "DEP", "PMUN", 2025, 800000),
    )
    records = list(InseeCommunesProvider().read(archive(tmp_path / "insee", files)))
    figures, problems = summary(records)
    # Nobody is a figure, not a gap.
    assert figures == {"49018/1975": 6000, "49018/2025": 11000, "55039/2025": 0}
    assert problems == ["49018/2024", "49018/2023"]
    first, second = records[:2]
    assert (first.label, first.valid.start.earliest) == ("Baugé", date(1975, 2, 20))
    assert second.valid.start.earliest == date(2025, 1, 1)
    assert first.population != second.population


def register(limits_on, *rows):
    header = [
        ["Gemeinden in Deutschland"],
        [],
        ["Satz-art", "Text-kenn-zeichen", "Regionalschlüssel", *[None] * 4, "Gemeindename"],
        [None, None, "Land", "RB", "Kreis", "VB", "Gem", None, None, "insgesamt"],
        [None, None, f"Gebietsstand am {limits_on}"],
        [],
        [],
    ]
    return workbook(header + [list(row) for row in rows])


def test_the_municipalities_of_germany_have_the_code_of_their_year(tmp_path):
    forest = ("60", "66", "09", "2", "73", "9444", "444", "Ein Wald", 88.7, 0)
    path = archive(
        tmp_path / "register",
        {
            "31122016.xlsx": register(
                "31.12.2016",
                ("40", "41", "05", "1", "54", None, None, "Kleve", 1, 300000),
                ("60", "63", "05", "1", "54", "0036", "036", "Kleve, Stadt", 97.8, 49000),
                ("60", "64", "05", "1", "54", "0028", "028", "Kerken", 58.2, "/"),
                ("60", "66", "07", "", "00", "9999", "999", "Kondominium", 6.2, None),
                forest,
                forest,
            ),
            "31122017.xlsx": register("31.12.2017", forest, (*forest[:-1], 3)),
            "31122018.xlsx": register("31.12.2018"),
        },
    )
    records = list(DestatisGemeindenProvider().read(path))
    figures, problems = summary(records)
    assert figures == {"05154036/31122016": 49000, "09273444/31122016": 0}
    assert problems == ["05154028/31122016", "31122017.xlsx", "31122018.xlsx"]
    kleve = records[0]
    assert (kleve.label, kleve.coded_on) == ("Kleve, Stadt", date(2016, 12, 31))
    assert kleve.valid.start.earliest == date(2017, 1, 1)
    assert "2011" in kleve.population


def places(first, last, *rows):
    years = ",".join(f"POPESTIMATE{year}" for year in range(first, last + 1))
    lines = [f"SUMLEV,STATE,COUNTY,PLACE,COUSUB,NAME,STNAME,{years}"]
    for level, code, name, value in rows:
        figures = ",".join([str(value)] * (last - first + 1))
        lines.append(f"{level},{code[:2]},000,{code[2:]},00000,{name},Alabama,{figures}")
    return "\n".join(lines).encode("latin-1")


NINETIES = """(SU-99-7)  Population Estimates for Places:  Annual Time Series,
           July 1, 1990 to July 1, 1999
FIPS State/Place Code and Area Name           7/1/99    7/1/98    7/1/97    7/1/96    7/1/95    7/1/94

01       Alabama                             4369862   4351037   4320281   4290403   4262731   4232965
01 07000 Birmingham city, AL                  249459    251657    252516    252392    254117    256353
16 76870 Stanley city, ID                         96        95        96        99        96        87
16 76870 Star city, ID                           747       722       699       682       667       653

FIPS State/Place Code and Area Name           7/1/93    7/1/92    7/1/91    7/1/90      Base
01 07000 Birmingham city, AL                  258477    260602    263110    265515    265940
"""  # noqa: E501


def test_each_decade_of_the_cities_of_the_united_states_has_its_own_file(tmp_path):
    files = {
        "su-99-7_us.txt": NINETIES,
        "sub-est00int.csv": places(
            2000,
            2010,
            ("040", "0100000", "Alabama", 4000000),
            ("162", "0107000", "Birmingham city", 240953),
            ("157", "0107000", "Birmingham city (pt.)", 240477),
            ("162", "0643280", "La Cañada Flintridge city", 20000),
        ),
        "sub-est2020int.csv": "A,B\n1,2\n",
        "sub-est2025.csv": places(2020, 2025, ("162", "0107000", "Birmingham city", 200226)),
    }
    records = list(CensusPlacesPopulationProvider().read(archive(tmp_path / "census", files)))
    figures, problems = summary(records)
    assert {key: figures[key] for key in ("0107000/1999", "0107000/1994", "0107000/1990")} == {
        "0107000/1999": 249459,
        "0107000/1994": 256353,
        "0107000/1990": 265515,
    }
    assert figures["0107000/2000"] == 240953
    assert figures["0107000/2025"] == 200226
    # 10 years, then 10 for each of two cities, then 6: the other file changed.
    assert len(figures) == 36
    assert problems == ["1676870/su-99-7_us.txt", "sub-est2020int.csv"]
    found = {r.key: r for r in records if not isinstance(r, Rejection)}
    assert found["0643280/2000"].label == "La Cañada Flintridge city"
    assert "avant le recensement" in found["0107000/1999"].population
    assert found["0107000/2000"].population == found["0107000/2025"].population


def test_the_last_estimates_of_the_cities_are_downloaded(monkeypatch, tmp_path):
    pages = {
        "datasets/": '<a href="2020-2024/"><a href="2020-2025/">',
        "datasets/2020-2025/": '<a href="state/">',
        "datasets/2020-2024/": '<a href="cities/">',
    }

    def fake_download(url, path, sha256=""):
        path.write_text(pages.get(url.partition("popest/")[2], url))

    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    provider, path = CensusPlacesPopulationProvider(), tmp_path / "census"
    provider.fetch(provider.describe(), path)
    with zipfile.ZipFile(path) as found:
        assert found.read("sub-est2024.csv").endswith(b"2020-2024/cities/totals/sub-est2024.csv")
        assert len(found.namelist()) == 4


def test_only_the_editions_since_1998_are_downloaded(monkeypatch, tmp_path):
    page = "".join(
        f'<a href="x/GVAuszugJ/{edition}_Auszug_GV.html">'
        for edition in ("19700527", "31121997", "31121998", "31122025")
    )
    monkeypatch.setattr(
        "worldincontext.providers.files.download",
        lambda url, path, sha256="": path.write_text(page),
    )
    provider, path = DestatisGemeindenProvider(), tmp_path / "register"
    provider.fetch(provider.describe(), path)
    assert zipfile.ZipFile(path).namelist() == ["31121998.xlsx", "31122025.xlsx"]


@pytest.fixture
def draw(db):
    def draw(territory, start, end=None):
        GeometryVersion.objects.create(
            territory=territory,
            perspective=Perspective.objects.get_or_create(
                key=LEVELS[3], defaults={"name": "x"}
            )[0],
            geometry=GEOSGeometry(
                "MULTIPOLYGON(((0 0, 1 0, 1 1, 0 1, 0 0)))", srid=4326
            ),
            source="test",
            valid=TemporalRange(
                PartialDate.day(date.fromisoformat(start)),
                PartialDate.day(date.fromisoformat(end)) if end else PartialDate.open(),
            ),
        )  # fmt: skip

    return draw


def test_a_figure_within_the_present_limits_is_not_given_to_smaller_ones(
    add_code,  # noqa: F811
    draw,
    monkeypatch,
    settings,
    tmp_path,
):
    settings.MEDIA_ROOT = tmp_path / "media"
    PipelineState.objects.update_or_create(
        code="ign-france-communes", defaults={"name": "x", "published_at": timezone.now()}
    )
    merged = add_code("insee-commune", "49018", "1943-01-01")
    draw(merged, "1943-01-01", "2013-01-01")
    draw(merged, "2013-01-01")
    moved = add_code("insee-commune", "78018", "1943-01-01", "1968-06-01")
    add_code("insee-commune", "95018", "1968-06-01", territory=moved)
    draw(moved, "1943-01-01")
    content = melodi(
        ("49018", "COM", "PMUN", 2012, 11000),
        ("49018", "COM", "PMUN", 2013, 11100),
        ("95018", "COM", "PSDC", 1968, 90000),
    )

    def fake_fetch(self, dataset, path):
        archive(path, content)
        return "0" * 64

    monkeypatch.setattr(InseeCommunesProvider, "fetch", fake_fetch)
    call_command("run_pipeline", "insee-communes-population")
    found = Observation.objects.current().values_list("series__subject__key", "value")
    assert {(key, int(value)) for key, value in found} == {
        (str(merged.pk), 11100),
        (str(moved.pk), 90000),
    }
    (issue,) = Issue.objects.all()
    assert issue.key == "insee-commune/49018/limits"
    assert set(CoverageRecord.objects.values_list("granularity", flat=True)) == {"city"}
