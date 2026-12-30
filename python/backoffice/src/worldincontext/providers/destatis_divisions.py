import io
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import openpyxl
from data_bridge import DownloadError, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .destatis import DestatisPopulationProvider
from .files import download_all, download_text

_EDITION = re.compile(r"GVAuszugJ/(\d{8})_Auszug_GV\.html")
#: The day of the count, for the editions before the yearly ones. The editions in between repeat
#: these counts within newer limits: they are not used.
_COUNTS = {
    "31121953": date(1953, 12, 31),
    "25091956": date(1956, 9, 25),
    "19610606": date(1961, 6, 6),
    "19700527": date(1970, 5, 27),
    "01011975": date(1974, 12, 31),
}
_YEARLY_SINCE = 1975
#: In the edition of 1956, the Saarland is counted on the eve of joining the Federal Republic.
_SAARLAND_1956 = ("25091956", "48", date(1956, 12, 31))
#: The codes of East Germany only exist from the reunification on.
_BEFORE_REUNIFICATION = "31121989"
_EAST = ("112", "12", "13", "14", "15", "16")
#: Codes that this register alone uses: by edition, those of the other sources.
_SAXONY = {
    "141": "61 66 67 71 73 77 78 81 82 88 91 93",
    "142": "62 63 64 72 80 84 85 86 87 90 92 94 95",
    "143": "65 74 75 79 83 89",
}
_OTHER_CODES = {
    _BEFORE_REUNIFICATION: {"11100": "11000"},
    # Without the first digit of the region, which the next edition gives.
    "31121994": {
        f"140{number}": region + number
        for region, numbers in _SAXONY.items()
        for number in numbers.split()
    },
}
#: Until 1994, the register keeps the first codes of Saxony, which others changed in 1991.
_FIRST_SAXONY, _FIRST_SAXONY_ON = "140", date(1990, 12, 31)
_COUNTED = "Population, somme des communes"
#: The first yearly edition that starts from each census.
_CENSUSES = ((2024, "2022"), (2012, "2011"))
_LIMITS_ON = re.compile(r"Gebietsstand am\s*(\d\d)\.(\d\d)\.(\d{4})")
#: Kinds of rows.
_LAND, _KREIS, MUNICIPALITY = "10", "40", "60"


class DestatisDivisionsProvider(DestatisPopulationProvider):
    """The population of the Länder and Kreise, added up from the register of municipalities.

    The figures of each year are within the limits of that year. No other official file without an
    account gives the Kreise of the past. The totals are those that Destatis publishes for the
    country at the time.
    """

    name = "destatis_divisions"
    display_name = "Destatis, Gemeindeverzeichnis"
    documentation_url = (
        "https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/"
        "_inhalt.html"
    )
    dataset_url = documentation_url
    citation = "Statistisches Bundesamt (Destatis), Gemeindeverzeichnis, Jahresausgaben"
    #: The first day of the figures to download.
    since = date.min

    def fetch(self, dataset, path):
        found = _EDITION.findall(download_text(dataset.url))
        editions = {e for e in found if (day := _counted_on(e)) and day >= self.since}
        if not editions:
            raise DownloadError(f"{dataset.url}: no edition was found.")
        folder = dataset.url.replace("_inhalt.html", "Administrativ/Archiv/GVAuszugJ/")
        return download_all(
            {
                f"{edition}.xlsx": f"{folder}{edition}_Auszug_GV.xlsx?__blob=publicationFile"
                for edition in sorted(editions, key=_counted_on)
            },
            path,
        )

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                edition = name.removesuffix(".xlsx")
                try:
                    yield from list(self.read_edition(open_edition(edition, archive.read(name))))
                except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
                    yield Rejection(name, f"The form of this file has changed: {error!r}")

    def read_edition(self, edition):
        return _add_up(edition)


@dataclass(frozen=True)
class Edition:
    """One file: the municipalities within the limits of a day, and what contains them."""

    name: str
    header: list[tuple]
    #: Those that have figures, and those of what contains them.
    rows: list[tuple]
    limits_on: date
    counted_on: date

    def column(self, title):
        found = [
            n for row in self.header for n, cell in enumerate(row) if str(cell).strip() == title
        ]
        if not found:
            raise ValueError(f"no column '{title}'")
        return found[0]


def open_edition(name, content):
    rows = _rows(content)
    header = rows[:7]
    text = " ".join(str(cell) for row in header for cell in row)
    day, month, year = map(int, _LIMITS_ON.search(text).groups())
    limits_on, counted_on = date(year, month, day), _counted_on(name)
    if abs(limits_on - counted_on) > timedelta(days=366):
        raise ValueError(f"the limits are those of {limits_on}")
    return Edition(name, header, [row for row in rows[7:] if row], limits_on, counted_on)


def _counted_on(edition):
    """The day of the figures of an edition, or None if it is not used."""
    if edition in _COUNTS:
        return _COUNTS[edition]
    if edition.startswith("3112") and int(edition[4:]) >= _YEARLY_SINCE:
        return date(int(edition[4:]), 12, 31)
    return None


def _add_up(source):
    edition, limits_on, counted_on = source.name, source.limits_on, source.counted_on
    land, population = source.column("Land"), source.column("insgesamt")
    aliases = dict(_OTHER_CODES.get(edition, {}))
    names, totals, hidden = {}, defaultdict(int), set()
    for row in source.rows:
        kind = str(row[0]).strip()
        if kind not in (_LAND, _KREIS, MUNICIPALITY):
            continue
        parts = [str(cell or "").strip() for cell in row[land : land + 3]]
        if kind == _KREIS and "/" in parts[1]:
            # A Kreis whose municipalities have two numbers: the last one is that of the Kreis.
            numbers = parts[1].split("/")
            parts[1] = numbers[-1]
            aliases |= {f"{parts[0]}{n}{parts[2]}": "".join(parts) for n in numbers}
        kreis = "".join(parts)
        kreis = aliases.get(kreis, kreis)
        if kind != MUNICIPALITY:
            names[parts[0] if kind == _LAND else kreis] = name_after(row, land)
            continue
        if edition == _BEFORE_REUNIFICATION and kreis.startswith(_EAST):
            continue
        value = row[population] if len(row) > population else None
        # Forests and lakes outside any municipality have no inhabitants, and an empty cell.
        if value in (None, "", "-", 0):
            continue
        if len(kreis) != 5:
            raise ValueError(f"'{kreis}' is not the code of a Kreis")
        if value == "/":  # Not published: the sum would be too small.
            hidden |= {parts[0], kreis}
            continue
        totals[parts[0]] += int(value)
        totals[kreis] += int(value)
    if not totals:
        raise ValueError("no figure was found")
    for code in sorted(hidden):
        totals.pop(code, None)
        yield Rejection(f"{code}/{edition}", "The figure of a municipality was not published.")
    for code, total in totals.items():
        coded_on = _FIRST_SAXONY_ON if code.startswith(_FIRST_SAXONY) else limits_on
        same_edition, saarland, other_day = _SAARLAND_1956
        is_saarland = edition == same_edition and code.startswith(saarland)
        figure_day = other_day if is_saarland else counted_on
        start = first_day(figure_day)
        yield PopulationRecord(
            key=f"{code}/{edition}",
            country=code,
            scheme="de-ags",
            label=names.get(code) or code,
            valid=TemporalRange(start, start + timedelta(days=1)),
            coded_on=start if is_saarland else coded_on,
            value=Decimal(total),
            population=_COUNTED + basis(edition),
        )


def _rows(content):
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True)
    names = ("Gemeindedaten", "Onlineprodukt_Gemeinden")
    (sheet,) = (sheet for sheet in book if sheet.title.startswith(names))
    sheet.reset_dimensions()  # Those of some editions are wrong.
    return list(sheet.iter_rows(values_only=True))


def first_day(day):
    """The end of 31 December is 1 January, as for the whole country."""
    return day + timedelta(days=(day.month, day.day) == (12, 31))


def name_after(row, land):
    """The first long text after the codes."""
    cells = (str(cell or "").strip() for cell in row[land + 3 :])
    return next((cell for cell in cells if cell and not cell.isdigit()), "")


def basis(edition):
    """The census that the figures of an edition start from, in the words of a reader."""
    if edition not in _COUNTS:
        for since, census in _CENSUSES:
            if int(edition[4:]) >= since:
                return f", à partir du recensement de {census}"
    return ""
