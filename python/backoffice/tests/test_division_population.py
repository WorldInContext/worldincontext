"""The population of the parts of a country, from small files with the form of the real ones."""

import io
import zipfile
from datetime import date

import openpyxl
import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django.utils import timezone
from django_data_bridge.models import Issue, PipelineState
from django_data_coverage.models import CoverageRecord, SourceRule
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_indicators.models import Observation
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.census_divisions_population import CensusDivisionsPopulationProvider
from worldincontext.providers.destatis_divisions import DestatisDivisionsProvider
from worldincontext.providers.insee_divisions import InseeDivisionsProvider
from worldincontext.society.population.divisions import CodesOfTheDay


@pytest.fixture
def add_code(db):
    def add(scheme, code, start, end=None, territory=None):
        territory = territory or Territory.objects.create(label=code)
        TerritoryCode.objects.create(
            territory=territory,
            scheme=CodeScheme.objects.get_or_create(key=scheme, defaults={"name": scheme})[0],
            code=code,
            source="test",
            valid=TemporalRange(
                PartialDate.day(date.fromisoformat(start)),
                PartialDate.day(date.fromisoformat(end)) if end else PartialDate.open(),
            ),
        )
        return territory

    return add


def summary(records):
    """The figures, and the keys of what was set aside."""
    records = list(records)
    figures = {r.key: int(r.value) for r in records if not isinstance(r, Rejection)}
    return figures, [r.key for r in records if isinstance(r, Rejection)]


def archive(path, files):
    with zipfile.ZipFile(path, "w") as file:
        for name, content in files.items():
            file.writestr(name, content)
    return path


def workbook(rows):
    book, content = openpyxl.Workbook(), io.BytesIO()
    book.active.title = "Gemeindedaten"
    for row in rows:
        book.active.append(row)
    book.save(content)
    return content.getvalue()


# France


def bdm(*areas):
    """``areas`` are (code, {year: (figure, status)}, attributes that differ)."""
    series = ""
    for code, figures, other in areas:
        said = {
            "REF_AREA": code, "SEXE": "0", "AGE": "00-", "UNIT_MEASURE": "INDIVIDUS",
            "UNIT_MULT": "0", "FREQ": "A", "LAST_UPDATE": "2026-01-14",
            "TITLE_FR": f"Estimations de population - Ensemble - Lieu {code}", **other,
        }  # fmt: skip
        values = "".join(
            f'<Obs TIME_PERIOD="{year}" OBS_VALUE="{value}" OBS_STATUS="{status}"/>'
            for year, (value, status) in figures.items()
        )
        said = " ".join(f'{name}="{value}"' for name, value in said.items())
        series += f"<Series {said}>{values}</Series>"
    return f"<DataSet>{series}</DataSet>"


def test_the_former_regions_are_the_sum_of_their_departments(tmp_path):
    path = tmp_path / "bdm.xml"
    path.write_text(
        bdm(
            ("D67", {2015: (100, "A"), 2016: (110, "A")}, {}),
            ("D68", {2014: (40, "A"), 2015: (50, "P"), 2016: (55, "P")}, {}),
            ("D971", {2016: (7, "A")}, {}),
            ("R44", {2016: (900, "A"), 2017: ("?", "A"), 2018: ("NaN", "O")}, {}),
            ("D67", {2015: (48, "A")}, {"SEXE": "1"}),
            ("D67", {2015: (12, "A")}, {"UNIT_MEASURE": "POURCENT"}),
            ("FM", {2015: (6000, "A")}, {}),
            ("F_H_IDF", {2015: (5000, "A")}, {}),
        )
    )
    records = list(InseeDivisionsProvider().read(path))
    figures, problems = summary(records)
    assert figures == {
        "D67/2015": 100, "D67/2016": 110, "D68/2014": 40, "D68/2015": 50, "D68/2016": 55,
        "D971/2016": 7, "R44/2016": 900, "R42/2015": 150, "R01/2016": 7,
    }  # fmt: skip
    assert problems == ["R44/2017"]
    (alsace,) = (r for r in records if getattr(r, "country", "") == "42")
    assert (alsace.scheme, alsace.status) == ("insee-region", "provisional")
    assert "somme des départements" in alsace.population
    path.write_text(bdm())
    assert summary(InseeDivisionsProvider().read(path)) == ({}, ["series"])


# Germany


def register(limits_on, *rows, title="insgesamt"):
    header = [
        ["Gemeinden in Deutschland"],
        [],
        ["Satz-art", "Gemeindeschlüssel", None, None, None, "Gemeindename", "Bevölkerung"],
        [None, "Land", "RB", "Kreis", "Gemeinde", None, title],
        [None, f"Gebietsstand am {limits_on}"],
        [],
        ["10", "05", "", "", None, "Nordrhein-Westfalen"],
    ]
    return workbook(header + [list(row) for row in rows])


def test_the_register_of_municipalities_is_added_up(tmp_path):
    path = archive(
        tmp_path / "register",
        {
            "31121953.xlsx": register(
                "31.12.1953",
                ("40", "05", "1/2", "32", None, "Düsseldorf-Mettmann"),
                ("60", "05", "1", "32", "211", "Angermund", 2305),
                ("60", "05", "2", "32", "311", "Gruiten", 3880),
                ("60", "05", "2", "32", "999", "Ein Wald", None),
            ),
            "25091956.xlsx": register(
                "25.09.1956",
                ("60", "05", "1", "11", "000", "Düsseldorf", 10),
                ("60", "48", "1", "11", "000", "Saarbrücken", 20),
            ),
            "31121989.xlsx": register(
                "31.12.1989",
                ("60", "11", "1", "00", "000", "Berlin (West)", 2130525),
                ("60", "11", "2", "00", "000", "Berlin (Ost)", 1279212),
                ("60", "12", "0", "01", "000", "Brandenburg", 93441),
            ),
            "31121994.xlsx": register(
                "31.12.1994",
                ("40", "14", "0", "65", None, "Leipzig, Stadt"),
                ("60", "14", "0", "65", "000", "Leipzig, Stadt", 480000),
                ("60", "14", "0", "13", "000", "Auerbach", 7),
            ),
            "31122016.xlsx": register(
                "31.12.2016",
                ("60", "05", "1", "11", "000", "Düsseldorf", 613230),
                ("60", "05", "1", "54", "028", "Kerken", "/"),
                ("60", "05", "1", "54", "032", "Kleve", 49000),
                ("50", "07", "", "00", "999", "Kondominium", 0),
                ("60", "07", "", "00", "999", "Kondominium", 0),
            ),
            "31122024.xlsx": register("31.12.2024", title="Insg."),
        },
    )
    records = list(DestatisDivisionsProvider().read(path))
    figures, problems = summary(records)
    assert figures == {
        "05/31121953": 6185, "05232/31121953": 6185,
        "05/25091956": 10, "05111/25091956": 10, "48/25091956": 20, "48111/25091956": 20,
        "11/31121989": 2130525, "11000/31121989": 2130525,
        "14/31121994": 480007, "14365/31121994": 480000, "14013/31121994": 7,
        "05111/31122016": 613230,
    }  # fmt: skip
    # A sum without one of its parts would be wrong, and a file that changed is not guessed.
    assert problems == ["05/31122016", "05154/31122016", "31122024.xlsx"]
    found = {r.key: r for r in records if not isinstance(r, Rejection)}
    days = {key: str(found[key].valid.start.earliest) for key in found}
    assert days["05/31121953"] == "1954-01-01"
    assert (days["05/25091956"], days["48/25091956"]) == ("1956-09-25", "1957-01-01")
    assert found["05232/31121953"].label == "Düsseldorf-Mettmann"
    assert found["05/31121953"].coded_on == date(1953, 12, 31)
    assert found["14013/31121994"].coded_on == date(1990, 12, 31)
    assert "2011" in found["05111/31122016"].population


def test_only_the_editions_with_their_own_count_are_downloaded(monkeypatch, tmp_path):
    page = "".join(
        f'<a href="x/GVAuszugJ/{edition}_Auszug_GV.html">'
        for edition in ("31121953", "31121954", "19610606", "31121975", "31122025", "20110509")
    )

    def fake_download(url, path, sha256=""):
        path.write_text(page if url.endswith("_inhalt.html") else url)

    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    provider, path = DestatisDivisionsProvider(), tmp_path / "register"
    provider.fetch(provider.describe(), path)
    assert zipfile.ZipFile(path).namelist() == [
        "31121953.xlsx", "19610606.xlsx", "31121975.xlsx", "31122025.xlsx",
    ]  # fmt: skip
    page = "<p>Wartung</p>"
    with pytest.raises(DownloadError, match="no edition"):
        provider.fetch(provider.describe(), path)


# United States


def table(columns, *rows):
    return "\n".join([columns, *rows])


def years(first, last):
    return ",".join(f"POPESTIMATE{year}" for year in range(first, last + 1))


def ten(value):
    return ",".join([str(value)] * 10)


CENSUS = {
    "stch-icen1990.txt": "90  09001  0 1 1    223\n90  09001  0 2 1    214\n90  09003  1 1 1  1\n",
    "co-est00int-tot.csv": table(
        f"SUMLEV,STATE,COUNTY,STNAME,CTYNAME,{years(2000, 2009)}",
        f"40,9,0,Connecticut,Connecticut,{ten(30)}",
        f"50,9,1,Connecticut,Fairfield County,{ten(20)}",
    ),
    "prm-est00int-agesex-5yr.csv": table(
        f"SUMLEV,MUNICIPIO,NAME,SEX,AGEGRP,{years(2000, 2009)}",
        f"50,1,Adjuntas Municipio,0,0,{ten(19)}",
        f"50,1,Adjuntas Municipio,1,0,{ten(9)}",
        f"50,21,Bayamón Municipio,0,0,{ten(200)}",
    ),
    "cc-est2020int-agesex-all.csv": table(
        "SUMLEV,STATE,COUNTY,STNAME,CTYNAME,YEAR,POPESTIMATE",
        "50,9,1,Connecticut,Fairfield County,1,1",
        "50,9,1,Connecticut,Fairfield County,2,40",
        "50,9,1,Connecticut,Fairfield County,12,3",
    ),
    "cc-est2020int-agesex-72.csv": table(
        "SUMLEV,MUNICIPIO,NAME,YEAR,POPESTIMATE", "050,001,Adjuntas Municipio,2,18"
    ),
    "co-est2021-alldata.csv": table(
        f"SUMLEV,STATE,COUNTY,STNAME,CTYNAME,{years(2020, 2021)}",
        "050,09,001,Connecticut,Fairfield County,51,52",
        "050,02,261,Alaska,Former Census Area,5,6",
    ),
    "co-est2022-alldata.csv": table(
        f"SUMLEV,STATE,COUNTY,STNAME,CTYNAME,{years(2020, 2022)}",
        "040,09,000,Connecticut,Connecticut,60,61,62",
        "050,09,190,Connecticut,Western Connecticut Planning Region,58,59,60",
    ),
    "NST-EST2023-ALLDATA.csv": table(
        f"SUMLEV,STATE,NAME,{years(2020, 2023)}",
        "010,00,United States,1,2,3,4",
        "040,09,Connecticut,70,71,72,73",
        "040,72,Puerto Rico,80,81,82,83",
    ),
    "prm-est2022-pop.xlsx": workbook(
        [
            ["Geographic Area", "April 1, 2020 Estimates Base", "Population Estimate"],
            [None, None, 2020, 2021, 2022],
            ["Puerto Rico", 3, 3, 3, 3],
            [".Adjuntas Municipio, Puerto Rico", 1, 17, 16, 15],
        ]
    ),
}


def test_each_decade_of_the_states_and_counties_has_its_own_files(tmp_path):
    path = archive(tmp_path / "census", CENSUS)
    records = list(CensusDivisionsPopulationProvider().read(path))
    figures, problems = summary(records)
    assert problems == []
    expected = {
        "09001/1990": 437, "09/1990": 438, "09/2000": 30, "09001/2009": 20, "72021/2000": 200,
        "72/2005": 219, "09001/2010": 40, "72001/2010": 18, "72/2010": 18,
        # The former county of Connecticut, then the region that replaced it.
        "09001/2021": 52, "09190/2022": 60, "72001/2022": 15,
        # The latest estimates of the states win.
        "09/2020": 70, "09/2023": 73, "72/2023": 83,
    }  # fmt: skip
    assert {key: figures.get(key) for key in expected} == expected
    assert {"02261/2020", "09001/2020", "09001/2011", "09001/2022", "00/2020"} & set(figures) == {
        "09001/2020"
    }
    (fairfield,) = (r for r in records if r.key == "09001/2010")
    assert (fairfield.label, fairfield.coded_on) == ("Fairfield County", date(2010, 7, 1))


def test_a_file_of_the_census_bureau_that_changed_is_named(tmp_path):
    files = CENSUS | {"co-est2021-alldata.csv": "A,B\n1,2\n", "stch-icen1990.txt": "90 1 2\n"}
    path = archive(tmp_path / "census", files)
    _, problems = summary(CensusDivisionsPopulationProvider().read(path))
    assert problems == ["stch-icen1990.txt", "co-est2021-alldata.csv"]


def test_the_latest_estimates_differ_for_states_and_counties(monkeypatch, tmp_path):
    pages = {
        "datasets/": '<a href="2020-2021/"><a href="2020-2022/"><a href="2020-2023/">',
        "datasets/2020-2023/": '<a href="state/">',
        "datasets/2020-2022/": '<a href="state/"><a href="counties/">',
        "tables/2020-2023/": '<a href="state/">',
        "tables/2020-2022/": '<a href="municipios/">',
    }

    def fake_download(url, path, sha256=""):
        path.write_text(pages.get(url.partition("popest/")[2], "content"))

    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    provider, path = CensusDivisionsPopulationProvider(), tmp_path / "census"
    provider.fetch(provider.describe(), path)
    names = zipfile.ZipFile(path).namelist()
    assert {*CENSUS} <= {*names}


# Territories


def test_a_code_designates_the_place_that_had_it_that_day(add_code):
    seine_et_oise = add_code("insee-departement", "78", "1943-01-01", "1968-01-01")
    yvelines = add_code("insee-departement", "78", "1968-01-01")
    codes = CodesOfTheDay("insee-departement")
    assert codes.find("78", date(1967, 12, 31)) == [str(seine_et_oise.pk)]
    assert codes.find("78", date(1968, 1, 1)) == [str(yvelines.pk)]
    assert codes.find("78", date(1900, 1, 1)) == codes.find("99", date(2000, 1, 1)) == []

    dade = add_code("us-fips", "12025", "1990-01-01", "1997-07-22")
    add_code("us-fips", "12086", "1997-07-22", territory=dade)
    new = add_code("us-fips", "08014", "2001-11-15")
    codes = CodesOfTheDay("us-fips")
    assert codes.find("12086", date(1990, 7, 1)) == []
    assert codes.find("12086", date(1990, 7, 1), is_present=True) == [str(dade.pk)]
    # It did not exist yet, under any code.
    assert codes.find("08014", date(2000, 7, 1), is_present=True) == []
    assert codes.find("08014", date(2002, 7, 1)) == [str(new.pk)]


def test_the_figures_of_a_region_reach_the_one_of_their_day(
    add_code, monkeypatch, settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path / "media"
    PipelineState.objects.update_or_create(
        code="ign-france-divisions", defaults={"name": "x", "published_at": timezone.now()}
    )
    add_code("insee-departement", "67", "1943-01-01")
    alsace = add_code("insee-region", "42", "1982-03-02", "2016-01-01")
    grand_est = add_code("insee-region", "44", "2016-01-01")
    content = bdm(
        ("D67", {2015: (100, "A")}, {}),
        ("D68", {2015: (50, "A")}, {}),
        ("R44", {2015: (890, "A"), 2016: (900, "A")}, {}),
    )

    def fake_fetch(self, dataset, path):
        path.write_text(content)
        return "0" * 64

    monkeypatch.setattr(InseeDivisionsProvider, "fetch", fake_fetch)
    call_command("run_pipeline", "insee-divisions-population")
    found = Observation.objects.current().filter(series__subject__label__in=["Alsace", "Lieu R44"])
    found = found.values_list("series__subject__key", "value")
    assert {(key, int(value)) for key, value in found} == {
        (str(alsace.pk), 150),
        (str(grand_est.pk), 900),
    }
    # One issue for a code, whatever the number of its figures.
    assert {issue.key.split("/Lieu")[0] for issue in Issue.objects.all()} == {
        "insee-departement/68/0",
        "insee-region/44/0",
    }
    rule = SourceRule.objects.get()
    assert (rule.authority, rule.subject_key) == ("official", "")
    assert set(CoverageRecord.objects.values_list("granularity", flat=True)) == {"division"}
