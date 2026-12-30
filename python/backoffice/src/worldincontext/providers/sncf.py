"""The stations of France, how many people use them, and how punctual the trains are.

From the open data of SNCF: one file for each subject, without account nor key.
"""

import csv
import re
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from io import TextIOWrapper

from data_bridge import DataProvider, Fact, Rejection
from django_infrastructures.loading import InfrastructureFact
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.networks.infrastructures.kinds import STATIONS
from worldincontext.society.population.records import PopulationRecord

from .files import download_all
from .ign_divisions import REGIONS

_DATASETS = "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets"
_PAGE = "https://ressources.data.sncf.com/explore/dataset"
_DEPARTMENT, _REGION = "insee-departement", "insee-region"
_TENTH = Decimal("0.1")
#: The code of a station, in the lists of its own country and of its neighbours.
UIC = "uic"


class _SncfProvider(DataProvider):
    """What the files of SNCF have in common: where they are, and their licence."""

    abstract = True
    publisher = "SNCF"
    license = "ODbL 1.0"
    license_url = "https://opendatacommons.org/licenses/odbl/1-0/"
    documentation_url = "https://ressources.data.sncf.com/pages/accueil/"


def _export(dataset):
    return f"{_DATASETS}/{dataset}/exports/csv"


def _rows(file):
    return csv.DictReader(file, delimiter=";")


def _codes(text):
    """A large station has several codes, one for each part."""
    return [code for code in re.split(r"[;,\s]+", text) if code]


# The stations

#: The categories of SNCF, from its number of travellers. The rank says which come first.
_CATEGORIES = {"A": ("large", 1), "B": ("medium", 2), "C": ("small", 3)}
#: The source never says when a station opened. The present borders are used from this day too.
_SINCE = date(2025, 1, 1)


class SncfStationsProvider(_SncfProvider):
    name = "sncf_stations"
    display_name = "SNCF, gares de voyageurs"
    citation = "SNCF, Gares de voyageurs"
    dataset_url = _export("gares-de-voyageurs")
    site_url = f"{_PAGE}/gares-de-voyageurs/"

    def read(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in _rows(file):
                try:
                    latitude, longitude = map(float, row["position_geographique"].split(","))
                    # The highest of the parts of a station.
                    category, rank = _CATEGORIES[min(_codes(row["segment_drg"]))]
                except (KeyError, ValueError):
                    yield Rejection(row["id"], f"{row['nom']}: no position or category.")
                    continue
                yield Fact(
                    row["id"],
                    InfrastructureFact(
                        kind=STATIONS,
                        category=category,
                        shape={"type": "Point", "coordinates": [longitude, latitude]},
                        valid=TemporalRange(PartialDate.unknown(), PartialDate.open()),
                        seen_on=_SINCE,
                        code=" ".join(_codes(row["codes_uic"])),
                        name=row["nom"],
                        rank=rank,
                    ),
                )


# Their travellers

_YEAR = re.compile(r"total_?voyageurs_?(\d{4})")


class SncfTravellersProvider(_SncfProvider):
    """The travellers of each year, by station, or added up by department and region.

    SNCF counts in another way since 2025, in another file: the two are never mixed.
    """

    name = "sncf_travellers"
    display_name = "SNCF, fréquentation en gares"

    def __init__(self, dataset, *, title, counted, by_station):
        super().__init__()
        self.dataset = dataset
        self.counted = counted
        self.by_station = by_station
        self.citation = f"SNCF Gares & Connexions, {title}"
        self.site_url = f"{_PAGE}/{dataset}/"
        self.dataset_url = _export(dataset)

    def fetch(self, dataset, path, **query):
        # Only the list of stations says in which municipality they are.
        urls = {"travellers.csv": dataset.url, "stations.csv": _export("gares-de-voyageurs")}
        return download_all(urls, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            with archive.open("stations.csv") as file:
                municipalities = {
                    code: row["codeinsee"]
                    for row in _rows(TextIOWrapper(file, "utf-8-sig"))
                    for code in _codes(row["codes_uic"])
                }
            with archive.open("travellers.csv") as file:
                rows = _rows(TextIOWrapper(file, "utf-8-sig"))
                years = {
                    column: int(year[1])
                    for column in rows.fieldnames or ()
                    if (year := _YEAR.fullmatch(column))
                }
                if not years:
                    raise ValueError("The file has no year.")
                if self.by_station:
                    yield from self._stations(rows, years)
                else:
                    yield from self._sums(rows, years, municipalities)

    def _figures(self, row, years):
        for column, year in years.items():
            if row[column]:
                yield year, int(Decimal(row[column]))

    def _stations(self, rows, years):
        for row in rows:
            for year, travellers in self._figures(row, years):
                if travellers:  # A 0 is a closed station, or one that was not counted.
                    code = row["code_uic_complet"]
                    yield self._record(UIC, code, row["nom_gare"], year, travellers, self.counted)

    def _sums(self, rows, years, municipalities):
        sums = defaultdict(int)
        for row in rows:
            place = municipalities.get(row["code_uic_complet"])
            # A closed station is no longer in the list. Its postal code starts like its department.
            department = _department(place or row["code_postal"].zfill(5))
            if not department:
                yield Rejection(row["code_uic_complet"], f"{row['nom_gare']} is not in France.")
                continue
            for year, travellers in self._figures(row, years):
                sums[_DEPARTMENT, department, year] += travellers
                sums[_REGION, _region(department, year), year] += travellers
        for (scheme, code, year), travellers in sums.items():
            counted = f"{self.counted}, additionnés gare par gare"
            yield self._record(scheme, code, code, year, travellers, counted)

    def _record(self, scheme, code, label, year, travellers, counted):
        return PopulationRecord(
            key=f"{scheme}/{code}/{year}",
            country=code,
            scheme=scheme,
            label=label,
            valid=TemporalRange.whole_year(year),
            value=Decimal(travellers),
            population=counted,
        )


def _department(code):
    known = {department for _, _, _, departments, _ in REGIONS for department in departments}
    found = code[:2]
    if found == "20":  # A postal code: they do not say which part of Corsica.
        return None
    return found if found in known else None


def _region(department, year):
    day = date(year, 7, 1)
    for code, start, end, departments, _ in REGIONS:
        if department in departments and start <= day and (end is None or day < end):
            return code
    raise ValueError(f"No region for {department} in {year}.")


_BEFORE = {
    "dataset": "frequentation-gares-archive",
    "title": "Fréquentation en gares, archive 2015-2024",
    "counted": "Voyageurs, comptés comme jusqu'en 2024",
}
_AFTER = {
    "dataset": "frequentation-gares",
    "title": "Fréquentation en gares",
    "counted": "Voyageurs, comptés comme depuis 2025",
}
TRAVELLERS_BY_STATION = SncfTravellersProvider(**_BEFORE, by_station=True)
TRAVELLERS_BY_STATION_SINCE_2025 = SncfTravellersProvider(**_AFTER, by_station=True)
TRAVELLERS_BY_DIVISION = SncfTravellersProvider(**_BEFORE, by_station=False)
TRAVELLERS_BY_DIVISION_SINCE_2025 = SncfTravellersProvider(**_AFTER, by_station=False)


# The regional trains

#: The regions as SNCF names them: their code until 2015, and since 2016. It kept the former ones
#: until the end of 2017, and even used two of their names for the new ones until 2020. The last
#: ones are lines that a subsidiary runs since 2025, which are no longer counted with the others.
_TER_REGIONS = {
    "Alsace": ("42", "44"), "Champagne Ardenne": ("21", "44"), "Lorraine": ("41", "44"),
    "Grand Est": (None, "44"),
    "Aquitaine": ("72", "75"), "Limousin": ("74", "75"), "Poitou Charentes": ("54", "75"),
    "Nouvelle Aquitaine": (None, "75"),
    "Auvergne": ("83", "84"), "Rhône Alpes": ("82", "84"), "Auvergne-Rhône-Alpes": (None, "84"),
    "Bourgogne": ("26", "27"), "Franche Comté": ("43", "27"),
    "Bourgogne-Franche-Comté": (None, "27"),
    "Basse Normandie": ("25", "28"), "Haute Normandie": ("23", "28"), "Normandie": (None, "28"),
    "Languedoc Roussillon": ("91", "76"), "Midi Pyrénées": ("73", "76"), "Occitanie": (None, "76"),
    "Nord Pas de Calais": ("31", "32"), "Picardie": ("22", "32"), "Hauts-de-France": (None, "32"),
    "Bretagne": ("53", "53"), "Centre": ("24", "24"), "Centre Val-de-Loire": (None, "24"),
    "Pays-de-la-Loire": ("52", "52"), "Provence Alpes Côte d'Azur": ("93", "93"),
    "Etoile Amiens": (None, "32"), "Loire Océan": (None, "52"), "Sud Azur": (None, "93"),
}  # fmt: skip
_FORMER_NAMES_UNTIL = "2017-12"


class SncfTerProvider(_SncfProvider):
    """The share of regional trains that reach the end of their line less than 5 minutes late."""

    name = "sncf_ter"
    display_name = "SNCF, régularité mensuelle TER"
    citation = "SNCF, Régularité mensuelle TER"
    dataset_url = _export("regularite-mensuelle-ter")
    site_url = f"{_PAGE}/regularite-mensuelle-ter/"
    counted = "Trains arrivés à leur terminus, hors trains supprimés"

    def read(self, path):
        groups = defaultdict(dict)
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in _rows(file):
                month, name = row["date"], row["region"]
                if name not in _TER_REGIONS:
                    yield Rejection(f"{name}/{month}", f"Unknown region: {name}.")
                    continue
                groups[_TER_REGIONS[name][month >= "2016"], month][name] = row
        for (code, month), rows in groups.items():
            if code is None:
                yield Rejection(f"{'+'.join(rows)}/{month}", "This region did not exist yet.")
                continue
            if "2016" <= month <= _FORMER_NAMES_UNTIL and _lacks_a_former_region(code, rows):
                continue
            try:
                value = _punctuality(list(rows.values()))
            except (InvalidOperation, ValueError) as error:
                yield Rejection(f"{code}/{month}", f"Unreadable figure: {error!r}")
                continue
            if value is None:
                continue
            yield PopulationRecord(
                key=f"{code}/{month}",
                country=code,
                scheme=_REGION,
                label=next(iter(rows)),
                valid=_month(month),
                value=value,
                population=self.counted,
            )


def _lacks_a_former_region(code, rows):
    """Whether the region is made of former ones, some of which are not in the file."""
    former = {name for name, (old, new) in _TER_REGIONS.items() if new == code and old}
    return not (former <= set(rows) or any(_TER_REGIONS[name][0] is None for name in rows))


def _punctuality(rows):
    """In %, of all the trains of these rows. None if one of them has no figure."""
    if any(not row["taux_de_regularite"] for row in rows):
        return None
    if len(rows) == 1:
        return Decimal(rows[0]["taux_de_regularite"]).quantize(_TENTH)
    ran = sum(int(row["nombre_de_trains_ayant_circule"]) for row in rows)
    late = sum(int(row["nombre_de_trains_en_retard_a_l_arrivee"]) for row in rows)
    return _share(ran - late, ran)


def _share(part, whole):
    if not 0 <= part <= whole or not whole:
        raise ValueError(f"{part} of {whole} trains on time")
    return (Decimal(part) * 100 / whole).quantize(_TENTH)


def _month(text):
    year, month = map(int, text.split("-"))
    following = date(year + month // 12, month % 12 + 1, 1)
    return TemporalRange(date(year, month, 1), following)


# The high-speed trains

#: Each name of the file, with that of the reader and the code of the station. A city with several
#: stations has none, since the file does not say which one, nor does a place outside France.
_TGV_PLACES = {
    "AIX EN PROVENCE TGV": ("Aix-en-Provence TGV", "87319012"),
    "ANGERS SAINT LAUD": ("Angers", "87484006"),
    "ANGOULEME": ("Angoulême", "87583005"),
    "ANNECY": ("Annecy", "87746008"),
    "ARRAS": ("Arras", "87342014"),
    "AVIGNON TGV": ("Avignon TGV", "87318964"),
    "BARCELONA": ("Barcelone", None),
    "BELLEGARDE (AIN)": ("Bellegarde", "87745000"),
    "BESANCON FRANCHE COMTE TGV": ("Besançon Franche-Comté TGV", "87300863"),
    "BORDEAUX ST JEAN": ("Bordeaux", "87581009"),
    "BREST": ("Brest", "87474007"),
    "CHAMBERY CHALLES LES EAUX": ("Chambéry", "87741009"),
    "DIJON VILLE": ("Dijon", "87713040"),
    "DOUAI": ("Douai", "87345009"),
    "DUNKERQUE": ("Dunkerque", "87281006"),
    "FRANCFORT": ("Francfort", None),
    "GENEVE": ("Genève", None),
    "GRENOBLE": ("Grenoble", "87747006"),
    "ITALIE": ("Italie", None),
    "LA ROCHELLE VILLE": ("La Rochelle", "87485003"),
    "LAUSANNE": ("Lausanne", None),
    "LAVAL": ("Laval", "87478404"),
    "LE CREUSOT MONTCEAU MONTCHANIN": ("Le Creusot TGV", "87694109"),
    "LE MANS": ("Le Mans", "87396002"),
    "LILLE": ("Lille", None),
    "LYON PART DIEU": ("Lyon Part-Dieu", "87723197"),
    "MACON LOCHE": ("Mâcon Loché TGV", "87725705"),
    "MADRID": ("Madrid", None),
    "MARNE LA VALLEE": ("Marne-la-Vallée", "87111849"),
    "MARSEILLE ST CHARLES": ("Marseille", "87751008"),
    "METZ": ("Metz", "87192039"),
    "MONTPELLIER": ("Montpellier", None),
    "MULHOUSE VILLE": ("Mulhouse", "87182063"),
    "NANCY": ("Nancy", "87141002"),
    "NANTES": ("Nantes", "87481002"),
    "NICE VILLE": ("Nice", "87756056"),
    "NIMES": ("Nîmes", "87775007"),
    "PARIS EST": ("Paris Est", "87113001"),
    "PARIS LYON": ("Paris Gare de Lyon", "87686006"),
    "PARIS MONTPARNASSE": ("Paris Montparnasse", "87391003"),
    "PARIS NORD": ("Paris Gare du Nord", "87271007"),
    # One of its halls.
    "PARIS VAUGIRARD": ("Paris Montparnasse", "87391003"),
    "PERPIGNAN": ("Perpignan", "87784009"),
    "POITIERS": ("Poitiers", "87575001"),
    "QUIMPER": ("Quimper", "87474098"),
    "REIMS": ("Reims", "87171009"),
    "RENNES": ("Rennes", "87471003"),
    "SAINT ETIENNE CHATEAUCREUX": ("Saint-Étienne", "87726000"),
    "ST MALO": ("Saint-Malo", "87478107"),
    "ST PIERRE DES CORPS": ("Saint-Pierre-des-Corps", "87571240"),
    "STRASBOURG": ("Strasbourg", "87212027"),
    "STUTTGART": ("Stuttgart", None),
    "TOULON": ("Toulon", "87755009"),
    "TOULOUSE MATABIAU": ("Toulouse", "87611004"),
    "TOURCOING": ("Tourcoing", "87286542"),
    "TOURS": ("Tours", "87571000"),
    "VALENCE ALIXAN TGV": ("Valence TGV", "87763029"),
    "VANNES": ("Vannes", "87476606"),
    "ZURICH": ("Zurich", None),
}


def _slug(name):
    plain = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]+", "-", plain).strip("-")


TGV_DESTINATION = "tgv-destination"
#: The name of each place where a high-speed train goes, by code.
TGV_DESTINATIONS = {_slug(name): name for name, _ in _TGV_PLACES.values()}


class SncfTgvProvider(_SncfProvider):
    """The share of high-speed trains on time, from a station to each other one."""

    name = "sncf_tgv"
    display_name = "SNCF, régularité mensuelle TGV par liaisons"
    citation = "SNCF, Régularité mensuelle TGV par liaisons (AQST)"
    dataset_url = _export("regularite-mensuelle-tgv-aqst")
    site_url = f"{_PAGE}/regularite-mensuelle-tgv-aqst/"
    counted = "Trains arrivés, hors trains supprimés"

    def read(self, path):
        trains, unknown = defaultdict(lambda: [0, 0]), set()
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in _rows(file):
                ends = row["gare_depart"], row["gare_arrivee"]
                if missing := [end for end in ends if end not in _TGV_PLACES]:
                    unknown.update(missing)
                    continue
                try:
                    ran = int(row["nb_train_prevu"]) - int(row["nb_annulation"])
                    late = int(row["nb_train_retard_arrivee"])
                except ValueError as error:
                    yield Rejection("/".join([row["date"], *ends]), f"Unreadable: {error!r}")
                    continue
                # The trains that go on abroad are sometimes apart from the others.
                count = trains[row["date"], *(_TGV_PLACES[end] for end in ends)]
                count[0] += ran
                count[1] += late
        for name in sorted(unknown):
            yield Rejection(name, "Unknown station.")
        nowhere = set()
        for (month, start, end), (ran, late) in trains.items():
            name, code = start
            destination = _slug(end[0])
            key = f"{_slug(name)}/{destination}/{month}"
            if code is None:
                nowhere.add(name)
            elif not ran and not late:
                continue  # No train that month, such as during the lockdown of 2020.
            elif late > ran:
                yield Rejection(key, f"{late} late trains out of {ran}.")
            else:
                yield PopulationRecord(
                    key=key,
                    country=code,
                    scheme=UIC,
                    label=name,
                    valid=_month(month),
                    value=_share(ran - late, ran),
                    population=self.counted,
                    dimensions=((TGV_DESTINATION, destination),),
                )
        for name in sorted(nowhere):
            yield Rejection(f"departures/{name}", f"{name} is not one station of France.")
