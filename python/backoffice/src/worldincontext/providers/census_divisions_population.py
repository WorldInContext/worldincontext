import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal

import openpyxl
from data_bridge import DownloadError, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .census import VINTAGE, CensusPopulationProvider
from .files import download_all, download_text

RESIDENTS_OF_PART = "Population résidente au 1er juillet"
_NINETIES = "stch-icen{year}.txt"
_TWO_THOUSANDS = "co-est00int-tot.csv"
_TWO_THOUSANDS_PUERTO_RICO = "prm-est00int-agesex-5yr.csv"
_TWENTY_TENS = ("cc-est2020int-agesex-all.csv", "cc-est2020int-agesex-72.csv")
_COUNTIES = "co-est{year}-alldata.csv"
_STATES = "NST-EST{year}-ALLDATA.csv"
_MUNICIPIOS = "prm-est{year}-pop.xlsx"
#: The last estimates with the former counties of Connecticut.
_FORMER_COUNTIES = _COUNTIES.format(year=2021)
_PUERTO_RICO = "72"
_FIRST_YEAR = 1990


class CensusDivisionsPopulationProvider(CensusPopulationProvider):
    """The population of the states and counties since 1990, from the U.S. Census Bureau.

    As for the whole country, each decade uses the estimates that agree with both censuses. No
    file gives the states of the 1990s and 2010s that way: they are the sum of their counties.
    """

    name = "census_divisions_population"
    display_name = "U.S. Census Bureau, population of states and counties"

    def fetch(self, dataset, path):
        datasets, tables = f"{dataset.url}datasets/", f"{dataset.url}tables/"
        vintages = sorted(set(VINTAGE.findall(download_text(datasets))), reverse=True)
        states = latest_vintage(vintages, datasets, "state")
        counties = latest_vintage(vintages, datasets, "counties")
        municipios = latest_vintage(vintages, tables, "municipios")
        between = f"{datasets}2010-2020/intercensal/county/asrh/"
        files = {
            _NINETIES.format(year=year): f"{tables}1990-2000/intercensal/st-co/"
            for year in range(1990, 2000)
        }
        files |= {
            _TWO_THOUSANDS: f"{datasets}2000-2010/intercensal/county/",
            _TWO_THOUSANDS_PUERTO_RICO: f"{datasets}2000-2010/intercensal/puerto-rico/",
            **{name: between for name in _TWENTY_TENS},
            _FORMER_COUNTIES: f"{datasets}2020-2021/counties/totals/",
            _COUNTIES.format(year=counties): f"{datasets}2020-{counties}/counties/totals/",
            _STATES.format(year=states): f"{datasets}2020-{states}/state/totals/",
            _MUNICIPIOS.format(year=municipios): f"{tables}2020-{municipios}/municipios/totals/",
        }
        return download_all({n: folder + n for n, folder in files.items()}, path, compress=True)

    def read(self, path):
        labels, figures, former = {}, {}, {}
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                try:
                    found = _figures(name, archive.read(name), labels)
                except (KeyError, LookupError, TypeError, ValueError) as error:
                    yield Rejection(name, f"The form of this file has changed: {error!r}")
                    continue
                if name == _FORMER_COUNTIES:
                    former = found
                else:
                    figures |= found
        current = {code for code, year in figures if year >= 2020}
        # The new estimates give the regions of Connecticut that replaced its counties.
        figures |= {
            (code, year): value
            for (code, year), value in former.items()
            if code not in current and code.startswith("09")
        }
        for (code, year), value in sorted(figures.items()):
            yield PopulationRecord(
                key=f"{code}/{year}",
                country=code,
                scheme="us-fips",
                label=labels.get(code, code),
                valid=TemporalRange.whole_year(year),
                coded_on=date(year, 7, 1),
                value=Decimal(value),
                status="estimated",
                population=RESIDENTS_OF_PART,
            )


def latest_vintage(vintages, folder, level):
    """States are published some months before counties: the last year that has ``level``."""
    for vintage in vintages:
        if f'href="{level}/"' in download_text(f"{folder}2020-{vintage}/"):
            return vintage
    raise DownloadError(f"{folder}: no estimates of '{level}' since 2020 were found.")


def _figures(name, content, labels):
    """The population on 1 July by code and year. ``labels`` is completed with the names."""
    if name.startswith("stch-"):
        return _nineties(name, content)
    if name.startswith("prm-est") and name.endswith(".xlsx"):
        return _municipios(name, content, labels)
    rows = _rows(content)
    if name == _TWO_THOUSANDS_PUERTO_RICO:
        rows = [row for row in rows if (row["SEX"], row["AGEGRP"]) == ("0", "0")]
        for row in rows:
            row |= {"STATE": _PUERTO_RICO, "COUNTY": row["MUNICIPIO"], "CTYNAME": row["NAME"]}
        return _with_states(_by_column(rows, range(2000, 2010), labels))
    if name == _TWO_THOUSANDS:
        return _by_column(rows, range(2000, 2010), labels)
    if name in _TWENTY_TENS:
        # The years are numbered: 1 is the census of April 2010, 2 is July 2010.
        found = {}
        for row in rows:
            code = _PUERTO_RICO if "MUNICIPIO" in row else f"{int(row['STATE']):02}"
            county = row.get("MUNICIPIO") or row["COUNTY"]
            year = 2008 + int(row["YEAR"])
            if 2010 <= year <= 2019 and int(row["YEAR"]) > 1:
                found[f"{code}{int(county):03}", year] = int(row["POPESTIMATE"])
        return _with_states(found)
    last = int(re.search(r"20\d\d", name)[0])
    return _by_column(rows, range(2020, last + 1), labels)


def _rows(content):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    return list(csv.DictReader(io.StringIO(text)))


def _by_column(rows, years, labels):
    found = {}
    for row in rows:
        if int(row["SUMLEV"]) not in (40, 50) or not row["STATE"].isdigit():
            continue
        code = f"{int(row['STATE']):02}"
        if int(row["SUMLEV"]) == 50:
            code += f"{int(row['COUNTY']):03}"
        labels[code] = row.get("CTYNAME") or row["NAME"]
        for year in years:
            found[code, year] = int(row[f"POPESTIMATE{year}"])
    return found


def _nineties(name, content):
    """One line for each county, age, sex, race and origin."""
    year = int(name[-8:-4])
    found = defaultdict(int)
    for line in content.decode("ascii").splitlines():
        _, code, _, _, _, number = line.split()
        found[code, year] += int(number)
    return _with_states(found)


def _municipios(name, content, labels):
    """Names without codes: those of the 2000s give them."""
    codes = {label: code for code, label in labels.items() if code.startswith(_PUERTO_RICO)}
    rows = list(openpyxl.load_workbook(io.BytesIO(content), read_only=True).active.values)
    years = next(row for row in rows if 2020 in row)
    found = {}
    for row in rows:
        area = str(row[0] or "")
        if not area.startswith("."):
            continue
        code = codes[area.strip(".").removesuffix(", Puerto Rico")]
        found |= {
            (code, year): int(value)
            for year, value in zip(years, row, strict=False)
            if type(year) is int
        }
    if not found:
        raise ValueError("no municipio was found")
    return found


def _with_states(counties):
    states = defaultdict(int)
    for (code, year), value in counties.items():
        states[code[:2], year] += value
    return {**counties, **states}
