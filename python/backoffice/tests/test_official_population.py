"""Germany and the United States: sources made of a workbook, or of several files."""

import io
import zipfile
from datetime import date

import openpyxl
import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import SourceRule
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_indicators.models import Observation
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.census import CensusPopulationProvider
from worldincontext.providers.destatis import DestatisPopulationProvider

HEADER = (
    "Statistik_Code", "Berichtsjahr", "Region", "Geschlecht", "Wert_Bevoelkerungszahl_Jahresende",
)  # fmt: skip
GERMANY = [
    (1989, "Insgesamt", 79112831), (1989, "Westdeutschland  ", 62679035),
    (1989, "Ostdeutschland ", 16433796), (1990, "Insgesamt", 79753227),
    (1990, "Westdeutschland", 63725653), (2024, "Insgesamt", 83577140),
]  # fmt: skip
LINK = '<a href="/x/statistischer-bericht-bevoelkerungsfortschreibung-zensus-2022-{}.xlsx?a=1&amp;v=4">'  # noqa: E501


def workbook(sheets):
    book, content = openpyxl.Workbook(), io.BytesIO()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(content)
    return content.getvalue()


def report(figures):
    rows = [(12411, year, area, "insgesamt  ", value) for year, area, value in figures]
    rows.append((12411, 1989, "Insgesamt", "weiblich ", 41003093))
    return workbook(
        {
            "Titel": [["Statistischer Bericht"], ["Erschienen am\u00a026. März 2026, korrigiert"]],
            "csv-12411-01": [HEADER, *rows],
        }
    )


def census():
    """The files of the Census Bureau, reduced to the lines that are read."""
    history = "\n".join(
        f" July 1, {year}      {year},000,000     1,000" for year in range(1900, 2000)
    )
    months = [(year, month) for year in range(2000, 2011) for month in (6, 7)]
    files = {
        "popclockest.txt": history,
        "us-est00int-tot.csv": "YEAR,MONTH,TOT_POP\n"
        + "".join(f"{year},{month},{year}{month:06}\n" for year, month in months),
        "nst-est2020int-pop.xlsx": workbook(
            {
                "a": [
                    ["Geographic Area", "April 1, 2010", "Population Estimate"],
                    [None, None, *range(2010, 2020), None],
                    ["United States", 1, *(year * 10 for year in range(2010, 2020)), 2],
                    ["Northeast", 1, *range(10), 2],
                ]
            }
        ),
        "NST-EST2021-ALLDATA.csv": "NAME,ESTIMATESBASE2020,POPESTIMATE2020,POPESTIMATE2021\n"
        "United States,1,331577814,332099860\nPuerto Rico,1,2,3\n",
    }  # fmt: skip
    for year in range(1990, 2000):
        files[f"us-est90int-07-{year}.csv"] = (
            f'Title: {year}\n\n"June 1, {year}","All Age",1,2,3\n"July 1, {year}","0",4,5,6\n'
            f'"July 1, {year}","All Age",{year}7,2,3\n'
        )
    return files


@pytest.fixture
def web(monkeypatch, tmp_path, settings):
    """Answers by the end of the address: no test uses the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    answers = {
        "_inhalt.html": LINK.format("jaehrlich-5124108247005") + LINK.format("5124108257005"),
        "5124108257005.xlsx?a=1&v=4": report(GERMANY),
        "datasets/": '<a href="2020-2020/"> <a href="2020-2021/"> <a href="2010-2020/">',
        **census(),
    }

    def fake_download(url, path, sha256=""):
        found = [content for end, content in answers.items() if url.endswith(end)]
        if not found:
            raise DownloadError(url)
        content = found[0] if isinstance(found[0], bytes) else found[0].encode()
        path.write_bytes(content)
        return f"{hash(content):x}".strip("-").zfill(64)

    monkeypatch.setattr("worldincontext.providers.destatis.download", fake_download)
    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    return answers


@pytest.fixture
def add_territory(world_loaded):
    def add(scheme, code):
        territory = Territory.objects.create(label=code)
        TerritoryCode.objects.create(
            territory=territory,
            scheme=CodeScheme.objects.get_or_create(key=scheme, defaults={"name": scheme})[0],
            code=code,
            source="test",
            valid=TemporalRange(PartialDate.day(date(1950, 1, 1)), PartialDate.open()),
        )
        return str(territory.pk)

    return add


def figures(territory):
    found = Observation.objects.current().filter(series__subject__key=territory)
    return {o.valid_from_earliest.isoformat(): int(o.value) for o in found}


def test_the_two_germanies_have_their_own_figures_before_the_reunification(web, add_territory):
    west, east = add_territory("wikidata", "Q713750"), add_territory("wikidata", "Q16957")
    germany = add_territory("iso-3166-1-alpha-3", "DEU")
    call_command("run_pipeline", "destatis-population")
    # At the end of 31 December is on 1 January.
    assert figures(west) == {"1990-01-01": 62679035}
    assert figures(east) == {"1990-01-01": 16433796}
    assert figures(germany) == {
        "1990-01-01": 79112831, "1991-01-01": 79753227, "2025-01-01": 83577140,
    }  # fmt: skip
    rules = SourceRule.objects.values_list("subject_key", "authority")
    assert set(rules) == {(key, "official") for key in (west, east, germany)}
    assert Observation.objects.first().published_on == date(2026, 3, 26)


def test_germany_is_imported_without_the_borders_of_the_past(web, add_territory):
    germany = add_territory("iso-3166-1-alpha-3", "DEU")
    call_command("run_pipeline", "destatis-population")
    assert len(figures(germany)) == 3
    assert {issue.key for issue in Issue.objects.all()} == {"country/Q713750", "country/Q16957"}
    assert SourceRule.objects.get().subject_key == germany


def test_a_report_that_changed_is_not_misread(web, tmp_path):
    path = tmp_path / "report"
    path.write_bytes(
        report([(2024, "Insgesamt", "."), (2024, "Ostdeutschland", 5), (2024, "?", 6)])
    )
    found = list(DestatisPopulationProvider().read(path))
    assert all(isinstance(item, Rejection) for item in found)
    assert {item.key for item in found} == {"Insgesamt/2024", "?/2024", "Westdeutschland"}
    web["_inhalt.html"] = "<p>Wartung</p>"
    provider = DestatisPopulationProvider()
    with pytest.raises(DownloadError, match="no link"):
        provider.fetch(provider.describe(), path)


def test_each_decade_of_the_united_states_comes_from_its_own_file(web, add_territory):
    key = add_territory("iso-3166-1-alpha-3", "USA")
    call_command("run_pipeline", "census-population")
    found = figures(key)
    assert len(found) == 122
    expected = {
        1900: 1900000000, 1989: 1989000000, 1990: 19907, 1999: 19997, 2000: 2000000007,
        2009: 2009000007, 2010: 20100, 2019: 20190, 2020: 331577814, 2021: 332099860,
    }  # fmt: skip
    assert {year: found[f"{year}-01-01"] for year in expected} == expected
    scopes = {
        year: Observation.objects.get(valid_from_earliest=date(year, 1, 1)).series.population
        for year in (1939, 1949, 1979, 1980)
    }
    assert len(set(scopes.values())) == 4
    assert "armées" in scopes[1949] and "armées" not in scopes[1980]
    assert all("sans Porto Rico" in scope for scope in scopes.values())
    # The archive does not change when its files do not.
    call_command("run_pipeline", "census-population")
    first, second = Run.objects.filter(pipeline__code="census-population")
    assert first.snapshot_id == second.snapshot_id


def test_a_file_that_changed_is_named_and_its_years_are_missing(web, tmp_path):
    web["us-est00int-tot.csv"] = "YEAR,TOTAL\n2000,5\n"
    provider, path = CensusPopulationProvider(), tmp_path / "archive"
    provider.fetch(provider.describe(), path)
    assert "NST-EST2021-ALLDATA.csv" in zipfile.ZipFile(path).namelist()
    problems = [item.key for item in provider.read(path) if isinstance(item, Rejection)]
    assert problems == ["us-est00int-tot.csv", *map(str, range(2000, 2010))]
