"""How many people born in each country live in each other one."""

from datetime import date, timedelta

import openpyxl
from data_bridge import DataProvider, Rejection, download
from django_temporal_core import TemporalRange

from worldincontext.links.records import LinkRecord, Partner

from .country_codes import codes_of_numbers

MIGRANTS = "migrants"
_SHEET = "Table 1"
_DESTINATION, _DESTINATION_CODE, _ORIGIN, _ORIGIN_CODE = (
    "Region, development group, country or area of destination",
    "Location code of destination",
    "Region, development group, country or area of origin",
    "Location code of origin",
)
#: The site refuses the default name of Python clients.
_USER_AGENT = "worldincontext-import/1.0"
#: From this code on, it is a group of countries, or an unknown origin.
_GROUPS = 900


class UnitedNationsMigrantsProvider(DataProvider):
    """Estimates of the 1st of July, every five years since 1990, then in 2024."""

    name = "un_migrants"
    display_name = "United Nations, International Migrant Stock"
    site_url = "https://www.un.org/development/desa/pd/content/international-migrant-stock"
    publisher = "United Nations"
    license = "CC BY 3.0 IGO"
    license_url = "https://creativecommons.org/licenses/by/3.0/igo/"
    dataset_version = "2024"
    dataset_url = (
        "https://www.un.org/development/desa/pd/sites/www.un.org.development.desa.pd/files/"
        "undesa_pd_2024_ims_stock_by_sex_destination_and_origin.xlsx"
    )
    citation = (
        "United Nations, Department of Economic and Social Affairs, Population Division (2024). "
        "International Migrant Stock 2024"
    )

    def fetch(self, dataset, path, **query):
        return download(dataset.url, path, sha256=dataset.sha256, user_agent=_USER_AGENT)

    def read(self, path):
        with path.open("rb") as file:  # The path has no extension.
            yield from self._links(openpyxl.load_workbook(file, read_only=True)[_SHEET])

    def _links(self, sheet):
        rows = sheet.iter_rows(values_only=True)
        header = next(row for row in rows if _DESTINATION_CODE in row)
        names = [_DESTINATION, _DESTINATION_CODE, _ORIGIN, _ORIGIN_CODE]
        places = [header.index(name) for name in names]
        # The same years come again, for men then for women.
        years = {}
        for place, year in enumerate(header):
            if str(year).isdecimal():
                years.setdefault(int(year), place)
        unknown = set()
        for row in rows:
            to_name, to_number, from_name, from_number = (row[place] for place in places)
            if to_number is None or int(to_number) >= _GROUPS or int(from_number) >= _GROUPS:
                continue
            origin = _country(from_number, from_name)
            destination = _country(to_number, to_name)
            for number, partner in ((from_number, origin), (to_number, destination)):
                if partner is None and number not in unknown:
                    unknown.add(number)
                    yield Rejection(f"number/{number}", f"No ISO code for the number {number}.")
            if origin is None or destination is None:
                continue
            for year, place in years.items():
                if not row[place]:
                    continue
                day = date(year, 7, 1)
                yield LinkRecord(
                    key=f"{origin.code}/{destination.code}/{year}",
                    kind=MIGRANTS,
                    origin=origin,
                    destination=destination,
                    valid=TemporalRange(day, day + timedelta(days=1)),
                    value=int(row[place]),
                )


def _country(number, name):
    code = codes_of_numbers().get(int(number))
    return code and Partner(code, name.strip().rstrip("*"))
