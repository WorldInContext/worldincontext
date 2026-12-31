"""The public contracts of France, crossed with IGN for their town and Insee for the companies."""

import hashlib
import json
import re
import tempfile
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import groupby
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from data_bridge import DataProvider, DownloadError, Fact, Rejection
from django_public_works.amounts import Amount
from django_public_works.contractors import Contractor
from django_public_works.loading import AwardedWorkFact
from django_temporal_core import TemporalRange
from django_temporal_core.places import PlaceRef

from worldincontext.providers.files import download_text
from worldincontext.providers.ign_places import (
    COMMUNE,
    DEPARTMENT,
    IgnPlacesProvider,
    features_of,
)
from worldincontext.providers.remote import tables_of
from worldincontext.providers.sirene import published_companies

_FILE = "decp.parquet"
_WORKS = "45"  # Division of the construction works in the European vocabulary (CPV).
_COLUMNS = [
    "uid",
    "id",
    "nature",
    "techniques",
    "objet",
    "codeCPV",
    "montant",
    "montant_anomalie",
    "dureeMois",
    "dateNotification",
    "datePublicationDonnees",
    "lieuExecution_code",
    "lieuExecution_typeCode",
    "acheteur_id",
    "acheteur_nom",
    "acheteur_categorie",
    "acheteur_commune_code",
    "titulaire_id",
    "titulaire_nom",
    "modification_id",
]
_CONTRACTS, _REGISTERS = "contracts.parquet", "registers.json"
_BATCH = 20_000
#: In euros without taxes. Under it, publication is not compulsory, and few buyers do it.
_THRESHOLD = 40_000
_SIRET = r"\d{14}"
#: Buyers whose works are all over an area, while many give the postal code of their office.
_WIDE_BUYERS = {
    "Groupement de communes",
    "Syndicat mixte",
    "Département",
    "Département outre-mer",
    "Région",
}
_CENT = Decimal("0.01")
#: Contracts have been published since October 2018, some of them older. A date outside is a typo.
_YEARS = range(2014, 2100)
_LONGEST = 50 * 12  # Months. Beyond, the duration only fills a form.
#: Cities whose districts have their own codes: start of the code of a district, city.
_DISTRICTS = {"751": "75056", "6938": "69123", "132": "13055"}
#: The same for their postal codes: IGN gives none for these cities.
_POSTAL_DISTRICTS = (
    (re.compile(r"75[01]\d\d"), "75056"),
    (re.compile(r"6900\d"), "69123"),
    (re.compile(r"130(0\d|1[0-6])"), "13055"),
)


class ContractsProvider(DataProvider):
    """Contracts signed by the public bodies of France, one per lot, with amount and companies.

    Buyers must publish them. Tens of platforms do it, each in its own files: this dataset brings
    them together and removes the repetitions. A contractor is only kept if the register of Insee
    says that it is a company and not a person.
    """

    abstract = True
    display_name = "Données essentielles de la commande publique, fichier consolidé"
    site_url = "https://www.data.gouv.fr/datasets/608c055b35eb4e6ee20eb325"
    documentation_url = site_url
    publisher = "Acheteurs publics français, données réunies par Colmo (decp.info)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = "daily"
    dataset_url = "https://www.data.gouv.fr/api/1/datasets/608c055b35eb4e6ee20eb325/"
    citation = (
        "Données essentielles de la commande publique, consolidées par Colmo ; noms des "
        "entreprises : Insee, base Sirene ; communes : IGN, ADMIN EXPRESS"
    )

    def is_wanted(self, codes):
        """Which contracts to read, from their codes in the CPV vocabulary."""
        raise NotImplementedError

    def choose(self, contracts):
        """The rows to keep, once all those of the wanted contracts are read."""
        return contracts

    def fetch(self, dataset, path):
        resources = json.loads(download_text(dataset.url))["resources"]
        url = next((r["url"] for r in resources if r["title"] == _FILE), None)
        if not url:
            raise DownloadError(f"{dataset.url}: no file named {_FILE}.")
        contracts = pa.concat_tables(
            tables_of(url, lambda rows: self.is_wanted(rows["codeCPV"]), _COLUMNS)
        )
        contracts = self.choose(contracts)
        holders = contracts["titulaire_id"]
        sirens = pc.utf8_slice_codeunits(holders, 0, 9)
        wanted = pc.unique(sirens.filter(pc.match_substring_regex(holders, f"^{_SIRET}$")))
        companies = published_companies(wanted.to_pylist())
        # What names a person is not even kept in the file.
        shown = pc.is_in(sirens, pa.array(sorted(companies), pa.string()))
        for column in ("titulaire_id", "titulaire_nom"):
            contracts = contracts.set_column(
                contracts.schema.get_field_index(column),
                column,
                pc.if_else(shown, contracts[column], pa.scalar(None, contracts[column].type)),
            )
        order = ["uid", "modification_id", *(name for name in _COLUMNS if name != "uid")]
        contracts = contracts.sort_by([(name, "ascending") for name in dict.fromkeys(order)])
        towns = features_of(
            IgnPlacesProvider.dataset_url, "commune", with_point=False, column="code_postal"
        )
        registers = {
            "towns": sorted([code, postal] for code, postal, _ in towns),
            "companies": companies,
        }
        # ZipInfo has a fixed date, so the same content always gives the same SHA-256.
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(path, "w") as archive:
            file = Path(folder) / _CONTRACTS
            pq.write_table(contracts, file, compression="zstd")
            archive.writestr(zipfile.ZipInfo(_CONTRACTS), file.read_bytes())
            text = json.dumps(registers, ensure_ascii=False, sort_keys=True)
            archive.writestr(zipfile.ZipInfo(_REGISTERS), text)
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            registers = json.loads(archive.read(_REGISTERS))
            towns, companies = _Towns(registers["towns"]), registers["companies"]
            with archive.open(_CONTRACTS) as file:
                for uid, rows in groupby(_rows(file), key=lambda row: row["uid"]):
                    yield _contract(uid, list(rows), towns, companies)


class DecpProvider(ContractsProvider):
    """Public works."""

    name = "decp"

    def is_wanted(self, codes):
        return pc.starts_with(codes, _WORKS)


class DecpPurchasesProvider(ContractsProvider):
    """Everything else that public bodies buy, from the threshold where they must publish it."""

    name = "decp_purchases"

    def is_wanted(self, codes):
        return pc.invert(pc.starts_with(codes, _WORKS))

    def choose(self, contracts):
        # A contract has several rows: all are kept if one of them reaches the threshold.
        large = contracts["uid"].filter(pc.greater_equal(contracts["montant"], _THRESHOLD))
        return contracts.filter(pc.is_in(contracts["uid"], pc.unique(large)))


def _rows(file):
    for batch in pq.ParquetFile(file).iter_batches(_BATCH):
        yield from batch.to_pylist()


def _contract(uid, rows, towns, companies):
    """One contract, from a row for each of its versions and of its contractors."""
    first, last = rows[0], rows[-1]
    title = _clean(last["objet"])
    if not title:
        return Rejection(uid, "No title.")
    signed = first["dateNotification"]
    if not signed or signed.year not in _YEARS:
        return Rejection(uid, f"No plausible date: {signed}")
    current = [row for row in rows if row["modification_id"] == last["modification_id"]]
    buyer = last["acheteur_id"] or ""
    is_buyer_known = bool(re.fullmatch(_SIRET, buyer))
    return Fact(
        uid,
        AwardedWorkFact(
            title=title,
            valid=_period(signed, last["dureeMois"]),
            place=towns.find(last),
            reference=_clean(last["id"])[:200],
            owner_name=_clean(last["acheteur_nom"])[:300],
            owner_scheme="siren" if is_buyer_known else "",
            owner_code=buyer[:9] if is_buyer_known else "",
            category_scheme="cpv",
            category_code=last["codeCPV"].strip(),
            amounts=tuple(_amounts(first, last)),
            contractors=tuple(_contractors(current, companies)),
            published_on=last["datePublicationDonnees"],
        ),
    )


def _clean(text):
    return " ".join((text or "").split())


def _period(signed, months):
    """From the signature to the end of the contract, or else the year of the signature."""
    if not months or not 0 < months <= _LONGEST:
        return TemporalRange.whole_year(signed.year)
    years, month = divmod(signed.month - 1 + int(months), 12)
    # The first days of the next month stand for the 29th to the 31st of a shorter one.
    start = date(signed.year + years, month + 1, 1)
    return TemporalRange(signed, date.fromordinal(start.toordinal() + signed.day - 1))


def _amounts(first, last):
    is_framework = "accord-cadre" in f"{first['nature']} {first['techniques']}".lower()
    signed, revised = _value(first), _value(last)
    if first["modification_id"] == 0 and signed:
        yield _amount("framework_ceiling" if is_framework else "contract", signed)
    if last["modification_id"] and revised and revised != signed:
        yield _amount("contract_revised", revised)


def _amount(kind, value):
    return Amount(kind=kind, value=value, currency="EUR", with_tax=False)


def _value(row):
    """Null when it only fills a form, or when it cannot be right, such as 99 billion."""
    if row["montant"] is None or row["montant_anomalie"] == "aberrant":
        return None
    value = Decimal(str(row["montant"])).quantize(_CENT)
    return value if value > 1 else None


def _contractors(rows, companies):
    names = {}
    for row in rows:
        siren = (row["titulaire_id"] or "")[:9]
        if siren in companies and (name := _clean(row["titulaire_nom"]) or companies[siren]):
            names.setdefault(siren, name)
    for siren, name in sorted(names.items()):
        yield Contractor(name=name, scheme="siren", code=siren)


class _Towns:
    """Finds the municipality of a contract, or else its department.

    A postal code often covers several municipalities. When the source is not more precise, the
    works that a municipality buys are placed there, if it is in the area that the source gives.
    Those of a wider buyer, such as a department, are not placed in the town of its office.
    """

    def __init__(self, rows):
        self.postal = dict(rows)
        self.by_postal = defaultdict(list)
        for code, postal in rows:
            self.by_postal[postal].append(code)
        self.departments = {_department(code) for code in self.postal}

    def find(self, row):
        kind = _clean(row["lieuExecution_typeCode"]).lower().replace("é", "e")
        code = _clean(row["lieuExecution_code"]).upper()
        if kind not in ("code postal", "code commune", "code departement"):
            return None
        code = code.zfill(2 if kind == "code departement" else 5)
        office = _city(row["acheteur_commune_code"] or "")
        is_town = row["acheteur_categorie"] == "Commune" and office in self.postal
        buyer = office if is_town else None
        town = self._town(kind, code, buyer)
        if town and not (town == office and row["acheteur_categorie"] in _WIDE_BUYERS):
            return PlaceRef(scheme=COMMUNE, code=town, level="municipality")
        department = code if kind == "code departement" else _department(code)
        if department not in self.departments:
            return None
        if buyer and _department(buyer) == department:
            return PlaceRef(scheme=COMMUNE, code=buyer, level="municipality")
        return PlaceRef(scheme=DEPARTMENT, code=department, level="department")

    def _town(self, kind, code, buyer):
        if kind == "code departement":
            return None
        # The two kinds of codes are sometimes taken for one another.
        if buyer and code in (buyer, self.postal[buyer]):
            return buyer
        if kind == "code commune":
            return code if (code := _city(code)) in self.postal else None
        for pattern, city in _POSTAL_DISTRICTS:
            if pattern.fullmatch(code):
                return city
        found = self.by_postal.get(code, ())
        return found[0] if len(found) == 1 else None


def _city(code):
    return next((city for start, city in _DISTRICTS.items() if code.startswith(start)), code)


def _department(code):
    """The department of a municipality, by its code or its postal code."""
    if not re.fullmatch(r"\d[\dAB]\d{3}", code):
        return ""
    if code.startswith("20"):
        return "2A" if code < "202" else "2B"
    return code[:3] if code.startswith(("97", "98")) else code[:2]
