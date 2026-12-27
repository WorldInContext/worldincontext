import csv
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from importlib.resources import files

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests
from data_bridge import DataProvider, DownloadError, Rejection
from django.contrib.gis.gdal import CoordTransform, SpatialReference
from django.contrib.gis.geos import Point
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.companies.records import CompanyRecord, Headquarters, Said
from worldincontext.providers.ign_places import IgnPlacesProvider, features_of
from worldincontext.providers.remote import RemoteFile

#: Brackets of employees from 250, the threshold of a large company in Europe: code of the
#: source, and lower and upper bounds.
_BRACKETS = {
    "32": (250, 499),
    "41": (500, 999),
    "42": (1000, 1999),
    "51": (2000, 4999),
    "52": (5000, 9999),
    "53": (10000, None),
}
_SMALLER = {
    "00": (0, 0),
    "01": (1, 2),
    "02": (3, 5),
    "03": (6, 9),
    "11": (10, 19),
    "12": (20, 49),
    "21": (50, 99),
    "22": (100, 199),
    "31": (200, 249),
}

#: First digit of the legal form: foreign companies, public companies, commercial companies, and
#: the other bodies of the trade register. Not public bodies nor associations.
_COMPANY_FORMS = [3, 4, 5, 6]

#: Parts of a file read at the same time.
_READERS = 8

_UNITS = "StockUniteLegale"
_PERIODS = "StockUniteLegaleHistorique"
_SITES = "StockEtablissement"
_PERIOD_COLUMNS = [
    "siren",
    "dateDebut",
    "etatAdministratifUniteLegale",
    "denominationUniteLegale",
    "categorieJuridiqueUniteLegale",
    "activitePrincipaleUniteLegale",
    "nomenclatureActivitePrincipaleUniteLegale",
    "nicSiegeUniteLegale",
]
_SITE_COLUMNS = [
    "siret",
    "statutDiffusionEtablissement",
    "libelleCommuneEtablissement",
    "libelleCommuneEtrangerEtablissement",
    "codeCommuneEtablissement",
    "codePaysEtrangerEtablissement",
    "coordonneeLambertAbscisseEtablissement",
    "coordonneeLambertOrdonneeEtablissement",
]
#: The source writes this when it does not know the first day of a period.
_NO_DAY = date(1900, 1, 1)
#: Projections of the official coordinates, by department of the overseas.
_LAMBERT_93 = 2154
_OVERSEAS = {"971": 5490, "972": 5490, "973": 2972, "974": 2975, "976": 4471, "977": 5490,
             "978": 5490}  # fmt: skip
#: The districts of three cities have a code here, but no town hall of their own in IGN's list.
_CITIES = {"751": "75056", "6938": "69123", "132": "13055"}


class SireneProvider(DataProvider):
    """The large French companies and their history, from the register of Insee.

    The register has 30 million entries, more than half of them sole traders. Only the companies
    with 250 employees or more are kept, and those asked for by their SIREN. The files are read
    on the server, a few columns at a time: nothing else is kept, and no name of a person.
    """

    name = "sirene"
    display_name = "Insee, base Sirene"
    site_url = "https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret"  # noqa: E501
    documentation_url = "https://www.sirene.fr/static-resources/documentation/v_sommaire_311.htm"
    publisher = "Insee"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_version = "monthly"
    dataset_url = "https://www.data.gouv.fr/api/1/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret/"  # noqa: E501
    citation = (
        "Insee, base Sirene des entreprises et de leurs établissements, et IGN, ADMIN EXPRESS "
        "pour le centre des communes, Licence Ouverte 2.0"
    )

    def fetch(self, dataset, path, *, sirens=()):
        urls = _file_urls(dataset.url)
        found = {}
        for unit in _rows(urls[_UNITS], _kept(sirens), [
            "siren", "trancheEffectifsUniteLegale", "anneeEffectifsUniteLegale",
            "dateCreationUniteLegale",
        ], also=["statutDiffusionUniteLegale", "categorieJuridiqueUniteLegale"]):  # fmt: skip
            found[unit.pop("siren")] = {**unit, "periods": []}
        units = pa.array(sorted(found), pa.string())
        for period in _rows(
            urls[_PERIODS], lambda rows: pc.is_in(rows["siren"], units), _PERIOD_COLUMNS
        ):
            found[period.pop("siren")]["periods"].append(period)
        for unit in found.values():
            unit["periods"].sort(key=lambda period: period["dateDebut"] or "")
        seats = {
            siren + period["nicSiegeUniteLegale"]
            for siren, unit in found.items()
            for period in unit["periods"]
            if period["nicSiegeUniteLegale"]
        }
        seats = pa.array(sorted(seats), pa.string())
        sites = {
            site.pop("siret"): site
            for site in _rows(
                urls[_SITES], lambda rows: pc.is_in(rows["siret"], seats), _SITE_COLUMNS
            )
        }
        content = json.dumps(
            {"units": found, "sites": sites, "towns": _towns(sites)},
            ensure_ascii=False,
            sort_keys=True,
            indent=0,
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        for siren, unit in content["units"].items():
            try:
                yield _company(siren, unit, content["sites"], content["towns"])
            except (KeyError, TypeError, ValueError) as error:
                yield Rejection(siren, f"Unreadable company: {error!r}")


def _file_urls(url):
    """The Parquet files of the last edition, by name."""
    try:
        answer = requests.get(url, timeout=60)
        answer.raise_for_status()
        resources = answer.json()["resources"]
    except (requests.RequestException, ValueError, KeyError) as error:
        raise DownloadError(f"{url}: {error}") from error
    found = {}
    for resource in resources:
        if resource["format"] == "parquet":
            for name in (_UNITS, _PERIODS, _SITES):
                if f"Fichier {name} " in resource["title"]:
                    found[name] = resource["url"]
    if missing := {_UNITS, _PERIODS, _SITES} - found.keys():
        raise DownloadError(f"{url}: no Parquet file for {', '.join(sorted(missing))}.")
    return found


def _kept(sirens):
    wanted = pa.array(sorted(sirens), pa.string())
    brackets = pa.array(_BRACKETS)

    def kept(rows):
        form = rows["categorieJuridiqueUniteLegale"]
        large = pc.and_(
            pc.is_in(rows["trancheEffectifsUniteLegale"], brackets),
            pc.is_in(pc.divide(form, 1000), pa.array(_COMPANY_FORMS, form.type)),
        )
        # Never a person (forms in 1000), even asked for, nor who refused to be published.
        public = pc.and_(
            pc.greater_equal(form, 2000), pc.equal(rows["statutDiffusionUniteLegale"], "O")
        )
        return pc.and_(pc.or_(large, pc.is_in(rows["siren"], wanted)), public)

    return kept


def _rows(url, kept, columns, also=()):
    """The rows of a Parquet file that pass a test, with these columns, as JSON can hold them."""
    with closing(RemoteFile(url)) as file, pq.ParquetFile(file) as table:
        metadata = table.metadata

    def read(group):
        with (
            closing(RemoteFile(url)) as file,
            pq.ParquetFile(file, metadata=metadata, pre_buffer=True) as table,
        ):
            rows = table.read_row_group(group, columns=[*columns, *also])
        return rows.filter(kept(rows)).select(columns).to_pylist()

    # Most of the time is spent waiting for the server.
    with ThreadPoolExecutor(_READERS) as readers:
        for rows in readers.map(read, range(metadata.num_row_groups)):
            for row in rows:
                yield {
                    name: value.isoformat() if isinstance(value, date) else value
                    for name, value in row.items()
                }


def _towns(sites):
    """The points of the town halls of IGN, for the sites whose position Insee does not know."""
    wanted = {
        code
        for site in sites.values()
        if (code := _known(site["codeCommuneEtablissement"]))
        and not _known(site["coordonneeLambertAbscisseEtablissement"])
    }
    if not wanted:
        return {}
    points = {}
    for layer in ("chef_lieu_de_commune_associee_ou_deleguee", "chef_lieu_de_commune"):
        for code, _, point in features_of(IgnPlacesProvider.dataset_url, layer, with_point=True):
            points[code] = point
    city = {
        code: next((city for start, city in _CITIES.items() if code.startswith(start)), code)
        for code in wanted
    }
    return {code: points[city[code]] for code in sorted(wanted) if city[code] in points}


def _known(text):
    """A text, or None if the source hides it or does not have it."""
    return None if text in (None, "", "[ND]") else str(text)


def _day(text):
    """A day of the source, or None if it is not known."""
    day = date.fromisoformat(text) if text else None
    return day if day and day > _NO_DAY else None


def _company(siren, unit, sites, towns):
    periods = unit["periods"]
    if not periods:
        raise ValueError("no period")
    starts = [_day(period["dateDebut"]) for period in periods]
    bounds = [
        TemporalRange(start or PartialDate.unknown(), end or PartialDate.open())
        for start, end in zip(starts, [*starts[1:], None], strict=True)
    ]

    def runs(value_of):
        """The successive values, with the period of each."""
        found = []
        for period, valid in zip(periods, bounds, strict=True):
            value = value_of(period)
            if found and found[-1][0] == value:
                found[-1] = value, TemporalRange(found[-1][1].start, valid.end)
            else:
                found.append((value, valid))
        return [(value, valid) for value, valid in found if value]

    names = runs(lambda period: _known(period["denominationUniteLegale"]))
    if not names:
        raise ValueError("no name")
    said = [Said(property="name", value=name, valid=valid) for name, valid in names]
    for form, valid in runs(lambda period: _known(period["categorieJuridiqueUniteLegale"])):
        label = _labels("legal-forms").get(form, "")
        said.append(Said(property="legal-form", value=form, label=label, valid=valid))
    for (scheme, code), valid in runs(_activity):
        label = _labels("naf-rev2").get(code, "") if scheme == "NAFRev2" else ""
        said.append(Said(property="activity", value=f"{scheme} {code}", label=label, valid=valid))
    bracket = (_BRACKETS | _SMALLER).get(unit["trancheEffectifsUniteLegale"])
    if bracket and unit["anneeEffectifsUniteLegale"]:
        low, high = bracket
        said.append(
            Said(
                property="workforce",
                value=f"{low} ou plus"
                if high is None
                else str(low)
                if low == high
                else f"{low} à {high}",
                number=Decimal(low),
                valid=TemporalRange.whole_year(unit["anneeEffectifsUniteLegale"]),
            )
        )
    seats = runs(lambda period: _known(period["nicSiegeUniteLegale"]))
    seats = ((sites.get(siren + nic), valid) for nic, valid in seats)
    return CompanyRecord(
        key=siren,
        label=names[-1][0],
        codes=(("siren", siren),),
        life=_life(_day(unit["dateCreationUniteLegale"]), periods, starts),
        said=tuple(said),
        headquarters=tuple(
            # The seat of a small company is often the home of its founder.
            _headquarters(
                site, valid, towns, exact=unit["trancheEffectifsUniteLegale"] in _BRACKETS
            )
            for site, valid in seats
            if site
        ),
    )


def _activity(period):
    code = _known(period["activitePrincipaleUniteLegale"])
    return code and (period["nomenclatureActivitePrincipaleUniteLegale"] or "", code)


def _life(created, periods, starts):
    """From the creation to the last closure, unless the company opened again since."""
    end = PartialDate.open()
    for period, start in zip(reversed(periods), reversed(starts), strict=True):
        if period["etatAdministratifUniteLegale"] != "C":
            break
        end = PartialDate.day(start) if start else PartialDate.unknown()
    if created and end.latest and created >= end.latest:  # Closed on the day it was created.
        end = PartialDate.day(created + timedelta(days=1))
    return TemporalRange(created or PartialDate.unknown(), end)


@cache
def _labels(name):
    """What the codes of a nomenclature mean."""
    file = files("worldincontext.companies") / "labels" / f"{name}.csv"
    with file.open(encoding="utf-8", newline="") as lines:
        return {row["code"]: row["label"] for row in csv.DictReader(lines)}


def _headquarters(site, valid, towns, *, exact):
    code = _known(site["codeCommuneEtablissement"]) or ""
    if site["statutDiffusionEtablissement"] != "O":
        return Headquarters(valid=valid, country="FR")
    if site["codePaysEtrangerEtablissement"]:  # A code of Insee, not of ISO.
        town = _known(site["libelleCommuneEtrangerEtablissement"]) or ""
        return Headquarters(valid=valid, place=town)
    longitude, latitude = _position(
        site["coordonneeLambertAbscisseEtablissement"],
        site["coordonneeLambertOrdonneeEtablissement"],
        code,
        decimals=4 if exact else 2,
    )
    if latitude is None and code in towns:
        exact = False
        longitude, latitude = (Decimal(degrees) for degrees in towns[code])
    return Headquarters(
        valid=valid,
        country="FR",
        place=_known(site["libelleCommuneEtablissement"]) or "",
        place_code=code,
        latitude=latitude,
        longitude=longitude,
        is_approximate=not exact,
    )


def _position(x, y, town, decimals):
    """Longitude and latitude: 4 decimals are about ten metres, 2 about one kilometre."""
    if not (_known(x) and _known(y)):
        return None, None
    point = Point(float(x), float(y))
    point.transform(_to_wgs84(_OVERSEAS.get(town[:3], _LAMBERT_93)))
    return tuple(Decimal(f"{degrees:.{decimals}f}") for degrees in point.coords)


@cache
def _to_wgs84(projection):
    return CoordTransform(SpatialReference(projection), SpatialReference(4326))
