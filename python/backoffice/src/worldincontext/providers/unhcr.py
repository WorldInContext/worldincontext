"""Refugees and asylum seekers, by country of origin and of asylum."""

import json
import zipfile
from datetime import date, timedelta

from data_bridge import DataProvider
from django_temporal_core import TemporalRange

from worldincontext.links.records import LinkRecord, Partner

from .files import download_all

REFUGEES, ASYLUM, PROTECTED = "refugees", "asylum-seekers", "protected-people"
_COLUMNS = {"refugees": REFUGEES, "asylum_seekers": ASYLUM, "oip": PROTECTED}
_FIRST_YEAR = 1951
#: The figures of the end of a year come out in June. Until then, those of its middle are there.
_PUBLISHED_AFTER = timedelta(days=181)
_LARGEST_YEAR = 20_000


class UnhcrProvider(DataProvider):
    """On 31 December of each year since 1951. Palestinians helped by UNRWA are not there."""

    name = "unhcr"
    display_name = "UNHCR, Refugee Population Statistics Database"
    site_url = "https://www.unhcr.org/refugee-statistics/"
    documentation_url = "https://api.unhcr.org/docs/refugee-statistics.html"
    publisher = "UNHCR"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_url = "https://api.unhcr.org/population/v1/population/"
    citation = "UNHCR, Refugee Population Statistics Database"

    def fetch(self, dataset, path, **query):
        last = (date.today() - _PUBLISHED_AFTER).year - 1
        urls = {
            f"{year}.json": f"{dataset.url}?limit={_LARGEST_YEAR}&page=1"
            f"&yearFrom={year}&yearTo={year}&coo_all=true&coa_all=true"
            for year in range(_FIRST_YEAR, last + 1)
        }
        return download_all(urls, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                answer = json.loads(archive.read(name))
                if answer["maxPages"] > 1:
                    raise ValueError(f"{name} has {answer['maxPages']} pages: increase the limit.")
                for row in answer["items"]:
                    yield from _links(row)


def _links(row):
    if row["coo_iso"] == row["coa_iso"]:
        return  # Displaced within their own country.
    day = date(row["year"], 12, 31)
    for column, kind in _COLUMNS.items():
        # A dash when the category did not exist.
        value = 0 if row[column] in (None, "-") else int(row[column])
        if value:
            yield LinkRecord(
                key=f"{kind}/{row['coo']}/{row['coa']}/{row['year']}",
                kind=kind,
                origin=Partner(row["coo_iso"], row["coo_name"].strip()),
                destination=Partner(row["coa_iso"], row["coa_name"].strip()),
                valid=TemporalRange(day, day + timedelta(days=1)),
                value=value,
            )
