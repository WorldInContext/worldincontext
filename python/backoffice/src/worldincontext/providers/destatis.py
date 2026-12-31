import html
import re
from datetime import date
from decimal import Decimal
from urllib.parse import urljoin

import openpyxl
from data_bridge import DataProvider, DownloadError, Rejection, download

from worldincontext.figures.records import FigureRecord, on_first_day
from worldincontext.providers.files import download_text
from worldincontext.territories import WIKIDATA

_REPORT = re.compile(r'href="([^"]*bevoelkerungsfortschreibung-[^"]*-(\d{13})\.xlsx[^"]*)"')
_SHEET = "csv-12411-01"
_COLUMNS = (
    "Berichtsjahr", "Region", "Geschlecht", "Wert_Bevoelkerungszahl_Jahresende",
)  # fmt: skip
_REUNIFICATION = 1990
_WHEN = "Population au 1er janvier (31 décembre à minuit)"
WHOLE_GERMANY = f"{_WHEN}, Allemagne dans ses frontières actuelles"
#: For each area of the report: the territory, its label, who is counted, and the last report
#: year to use. After the reunification, West and East are parts of Germany, not countries.
_AREAS = {
    "Insgesamt": (
        {"country": "DEU"}, "Allemagne", WHOLE_GERMANY, None,
    ),
    "Westdeutschland": (
        {"country": "Q713750", "scheme": WIKIDATA}, "Allemagne de l'Ouest",
        f"{_WHEN}, Allemagne de l'Ouest avec Berlin-Ouest", _REUNIFICATION - 1,
    ),
    "Ostdeutschland": (
        {"country": "Q16957", "scheme": WIKIDATA}, "Allemagne de l'Est",
        f"{_WHEN}, Allemagne de l'Est avec Berlin-Est", _REUNIFICATION - 1,
    ),
}  # fmt: skip
_MONTHS = (
    "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
    "Oktober", "November", "Dezember",
)  # fmt: skip
_PUBLISHED = re.compile(r"Erschienen am\s+(\d+)\. (\w+) (\d{4})")


class DestatisPopulationProvider(DataProvider):
    """The population of Germany since 1950, from the yearly report of Destatis.

    The API of Destatis needs an account. This report, a workbook, does not.

    Destatis counts at the end of 31 December. The figure is recorded for 1 January, which is
    the same instant: Eurostat publishes the same figures for that day.
    """

    name = "destatis_population"
    display_name = "Destatis, population"
    site_url = "https://www.destatis.de/"
    documentation_url = (
        "https://www.destatis.de/DE/Methoden/Qualitaet/Qualitaetsberichte/Bevoelkerung/"
        "bevoelkerungsfortschreibung.html"
    )
    publisher = "Statistisches Bundesamt (Destatis)"
    license = "Réutilisation libre, avec mention de la source"
    license_url = "https://www.destatis.de/DE/Service/Impressum/copyright-allgemein.html"
    # The page that links to every edition of the report: the latest one is used.
    dataset_url = (
        "https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/"
        "Bevoelkerungsstand/_inhalt.html"
    )
    citation = "Statistisches Bundesamt (Destatis), Bevölkerungsfortschreibung, tableau 12411-01"

    def fetch(self, dataset, path):
        # The number of the publication ends with the year of the report and the format.
        reports = {number: link for link, number in _REPORT.findall(download_text(dataset.url))}
        if not reports:
            raise DownloadError(f"{dataset.url}: no link to the report was found.")
        link = html.unescape(reports[max(reports)])
        return download(urljoin(dataset.url, link), path)

    def read(self, path):
        with path.open("rb") as file:
            book = openpyxl.load_workbook(file, read_only=True)
            published_on = _published_on(book.worksheets[0])
            header, *rows = book[_SHEET].iter_rows(values_only=True)
        columns = [header.index(name) for name in _COLUMNS]
        seen = set()
        for row in rows:
            year, area, sex, value = (row[column] for column in columns)
            if year is None or sex.strip() != "insgesamt":
                continue
            area = area.strip()
            key = f"{area}/{year}"
            if area not in _AREAS:
                yield Rejection(key, "Unknown area: the report has changed.")
                continue
            seen.add(area)
            country, label, population, last_year = _AREAS[area]
            if last_year and year > last_year:
                continue
            if not isinstance(value, int):
                yield Rejection(key, f"Not a number of persons: {value!r}")
                continue
            yield FigureRecord(
                key=key,
                **country,
                label=label,
                valid=on_first_day(year + 1),
                value=Decimal(value),
                population=population,
                published_on=published_on,
            )
        for area in _AREAS.keys() - seen:
            yield Rejection(area, "The report no longer has this area.")


def _published_on(title_page):
    for row in title_page.iter_rows(values_only=True):
        for cell in row:
            if found := _PUBLISHED.search(str(cell)):
                day, month, year = found.groups()
                return date(int(year), _MONTHS.index(month) + 1, int(day))
    return None
