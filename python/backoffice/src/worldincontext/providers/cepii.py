"""What each country sells to each other one, from the customs of both."""

import csv
import io
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange
from pyarrow import csv as tables

from worldincontext.links.records import LinkRecord, Partner
from worldincontext.society.population.records import WIKIDATA

from .files import write_archive
from .remote import RemoteFile

EXPORTS, ARMS = "exports", "arms-exports"

_COUNTRIES = "countries.csv"
#: Read from the server by parts of this size.
_PART = 1 << 23
#: In thousands of dollars. Under it, a flow is not kept: it says nothing of a country.
_SMALLEST = 10
#: Those that are not a country of the map under their ISO code.
_SPECIAL = {
    # "In practice, only trade of Taiwan is included under this code", says the FAQ of BACI.
    490: Partner("TWN", "Taïwan"),
    891: Partner("Q37024", "Serbie-et-Monténégro", WIKIDATA),
}
#: Two countries or more, that the source cannot tell apart.
_SEVERAL = {
    58: "Belgium and Luxembourg have one figure until 1998.",
    697: "Europe EFTA, not elsewhere specified.",
    711: "The Southern African Customs Union has one figure until 1999.",
}


class BaciProvider(DataProvider):
    """One figure for each flow, although the seller and the buyer rarely declare the same one."""

    name = "cepii_baci"
    display_name = "CEPII, BACI"
    site_url = "https://www.cepii.fr/CEPII/fr/bdd_modele/bdd_modele_item.asp?id=37"
    documentation_url = "https://www.cepii.fr/DATA_DOWNLOAD/baci/doc/baci_webpage.html"
    publisher = "CEPII"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/wp-content/uploads/2018/11/open-licence.pdf"
    dataset_version = "202601"
    dataset_url = "https://www.cepii.fr/DATA_DOWNLOAD/baci/data/BACI_HS92_V202601.zip"
    citation = (
        "CEPII, BACI (HS92, 202601) ; Gaulier, G. et Zignago, S. (2010), BACI: International "
        "Trade Database at the Product-Level, d'après UN Comtrade"
    )

    def fetch(self, dataset, path, **query):
        """Only the sums are kept: the source has 250 million rows, one for each product."""
        members = {}
        with (
            io.BufferedReader(RemoteFile(dataset.url), _PART) as file,
            zipfile.ZipFile(file) as source,
            tempfile.TemporaryDirectory() as folder,
        ):
            rows = Path(folder) / "rows.csv"
            for name in sorted(source.namelist()):
                if name.startswith("country_codes_"):
                    members[_COUNTRIES] = source.read(name).decode("utf-8-sig")
                elif name.startswith("BACI_"):
                    with source.open(name) as content, rows.open("wb") as copy:
                        while part := content.read(1 << 20):
                            copy.write(part)
                    members[f"{name.split('_Y')[1][:4]}.csv"] = _sums(rows)
        if len(members) < 2 or _COUNTRIES not in members:
            raise ValueError("The archive does not have the files that are expected.")
        return write_archive(members, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            countries = {
                int(row["country_code"]): Partner(row["country_iso3"], row["country_name"])
                for row in _rows(archive, _COUNTRIES)
            } | _SPECIAL
            told = set()
            for name in sorted(set(archive.namelist()) - {_COUNTRIES}):
                year = int(name.removesuffix(".csv"))
                valid = TemporalRange.whole_year(year)
                for row in _rows(archive, name):
                    seller, buyer = int(row["seller"]), int(row["buyer"])
                    if several := {seller, buyer} & _SEVERAL.keys():
                        for number in sorted(several - told):
                            yield Rejection(f"number/{number}", _SEVERAL[number])
                        told |= several
                        continue
                    yield LinkRecord(
                        key=f"{row['kind']}/{seller}/{buyer}/{year}",
                        kind=row["kind"],
                        origin=countries[seller],
                        destination=countries[buyer],
                        valid=valid,
                        value=int(row["dollars"]),
                    )


def _rows(archive, name):
    return csv.DictReader(io.StringIO(archive.read(name).decode()))


def _sums(path):
    """Dollars by seller and buyer, for all the products then for arms, as a text."""
    rows = tables.read_csv(path, convert_options=tables.ConvertOptions(include_columns=[*"ijkv"]))
    lines = ["kind,seller,buyer,dollars\n"]
    for kind, kept in ((EXPORTS, rows), (ARMS, rows.filter(pa.array(_are_arms(rows["k"]))))):
        sums = kept.group_by(["i", "j"]).aggregate([("v", "sum")])
        sums = sums.filter(pc.greater_equal(sums["v_sum"], _SMALLEST))
        for row in sums.sort_by([("i", "ascending"), ("j", "ascending")]).to_pylist():
            lines.append(f"{kind},{row['i']},{row['j']},{round(row['v_sum'] * 1000)}\n")
    return "".join(lines)


def _are_arms(products):
    """Arms and ammunition, then tanks and other armoured vehicles.

    Not the heading of warships: this edition of the codes puts other vessels with them, and one
    of these can cost more than all the arms that a country buys.
    """
    codes = products.to_numpy()
    return np.logical_or(codes // 10000 == 93, codes // 100 == 8710)
