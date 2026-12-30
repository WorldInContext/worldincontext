from datetime import date
from decimal import Decimal, InvalidOperation

from data_bridge import Rejection
from defusedxml import ElementTree

from worldincontext.society.population.records import PopulationRecord, on_first_day

from .insee import STATUSES, InseePopulationProvider

_SCHEMES = {"D": "insee-departement", "R": "insee-region"}
_COUNTED = "Population au 1er janvier"
_ADDED_UP = f"{_COUNTED}, somme des départements"
#: The areas that Insee does not give, made of departments: label and departments.
_LAST_OLD_REGIONS = 2015
_OLD_REGIONS = {
    "21": ("Champagne-Ardenne", "08 10 51 52"),
    "22": ("Picardie", "02 60 80"),
    "23": ("Haute-Normandie", "27 76"),
    "25": ("Basse-Normandie", "14 50 61"),
    "26": ("Bourgogne", "21 58 71 89"),
    "31": ("Nord-Pas-de-Calais", "59 62"),
    "41": ("Lorraine", "54 55 57 88"),
    "42": ("Alsace", "67 68"),
    "43": ("Franche-Comté", "25 39 70 90"),
    "54": ("Poitou-Charentes", "16 17 79 86"),
    "72": ("Aquitaine", "24 33 40 47 64"),
    "73": ("Midi-Pyrénées", "09 12 31 32 46 65 81 82"),
    "74": ("Limousin", "19 23 87"),
    "82": ("Rhône-Alpes", "01 07 26 38 42 69 73 74"),
    "83": ("Auvergne", "03 15 43 63"),
    "91": ("Languedoc-Roussillon", "11 30 34 48 66"),
}
#: Overseas, the region and the department are the same land.
_OVERSEAS = {
    "01": ("Guadeloupe", "971"),
    "02": ("Martinique", "972"),
    "03": ("Guyane", "973"),
    "04": ("La Réunion", "974"),
    "06": ("Mayotte", "976"),
}


class InseeDivisionsProvider(InseePopulationProvider):
    """The population of the regions and departments of France on 1 January since 1975."""

    name = "insee_divisions"
    display_name = "Insee, population des régions et départements"
    dataset_url = "https://bdm.insee.fr/series/sdmx/data/TCRED-ESTIMATIONS-POPULATION"
    citation = "Insee, Estimations de population par région et département (BDM)"

    def read(self, path):
        departments = {}
        found = False
        for series in ElementTree.parse(path).iter("Series"):
            area = series.get("REF_AREA", "")
            # Every sex and every age, in persons and not in shares.
            total = (series.get("SEXE"), series.get("AGE"), series.get("UNIT_MEASURE"))
            if total != ("0", "00-", "INDIVIDUS") or area[:1] not in _SCHEMES or "_" in area:
                continue
            if area[1:2].isdigit():
                found = True
                for record in _read_series(area, series):
                    if isinstance(record, PopulationRecord) and area[0] == "D":
                        departments.setdefault(area[1:], {})[record.valid] = record
                    yield record
        if not found:
            yield Rejection("series", "The source no longer has the series of the departments.")
            return
        for code, (label, members) in _OLD_REGIONS.items():
            yield from _add_up(code, label, members.split(), departments, _LAST_OLD_REGIONS)
        for code, (label, department) in _OVERSEAS.items():
            yield from _add_up(code, label, [department], departments)


def _read_series(area, series):
    published_on = date.fromisoformat(series.get("LAST_UPDATE"))
    if (series.get("FREQ"), series.get("UNIT_MULT")) != ("A", "0"):
        yield Rejection(area, "Not a yearly number of persons.")
        return
    for figure in series.iter("Obs"):
        year, status = figure.get("TIME_PERIOD"), figure.get("OBS_STATUS")
        if status == "O":  # The source has no figure.
            continue
        key = f"{area}/{year}"
        try:
            number = Decimal(figure.get("OBS_VALUE"))
            if not number.is_finite():
                raise ValueError(number)
            yield PopulationRecord(
                key=key,
                country=area[1:],
                scheme=_SCHEMES[area[0]],
                label=series.get("TITLE_FR").split(" - ", 2)[-1],
                valid=on_first_day(int(year)),
                value=number,
                status=STATUSES[status],
                population=_COUNTED,
                published_on=published_on,
            )
        except (InvalidOperation, KeyError, TypeError, ValueError) as error:
            yield Rejection(key, f"Unreadable figure: {error!r}")


def _add_up(code, label, members, departments, last_year=None):
    """A region, on the days when the figures of all its departments are known."""
    parts = [departments.get(member, {}) for member in members]
    for valid in sorted(set(parts[0]).intersection(*parts), key=lambda v: v.start.earliest):
        year = valid.start.earliest.year
        if last_year and year > last_year:
            continue
        records = [part[valid] for part in parts]
        statuses = {record.status for record in records}
        yield PopulationRecord(
            key=f"R{code}/{year}",
            country=code,
            scheme=_SCHEMES["R"],
            label=label,
            valid=valid,
            value=sum(record.value for record in records),
            status=statuses.pop() if len(statuses) == 1 else "provisional",
            population=_ADDED_UP if len(records) > 1 else _COUNTED,
            published_on=max(record.published_on for record in records),
        )
