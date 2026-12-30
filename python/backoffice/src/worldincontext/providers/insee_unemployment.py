import re
from datetime import date
from decimal import Decimal, InvalidOperation

from data_bridge import Rejection
from defusedxml import ElementTree
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .insee import STATUSES, InseePopulationProvider

_SCHEMES = {"D": "insee-departement", "R": "insee-region"}
#: Not FM (without the overseas) nor FR-D976, which is the country without Mayotte.
_AREA = re.compile(r"([DR])(\d\w\d?)")
_QUARTER = re.compile(r"(\d{4})-Q([1-4])")
#: Overseas, the region and the department are the same land.
_OVERSEAS = {"971": "01", "972": "02", "973": "03", "974": "04"}
_FORM = {
    "INDICATEUR": "TAUX_CHOMAGE_LOCALISE",
    "UNIT_MEASURE": "POURCENT",
    "UNIT_MULT": "0",
    "FREQ": "T",
}


class InseeUnemploymentProvider(InseePopulationProvider):
    """The unemployment rate of the regions and departments of France, quarter by quarter."""

    name = "insee_unemployment"
    display_name = "Insee, taux de chômage localisés"
    documentation_url = "https://www.insee.fr/fr/information/2862759"
    dataset_url = "https://bdm.insee.fr/series/sdmx/data/TAUX-CHOMAGE"
    citation = "Insee, Taux de chômage localisés par région et département (BDM)"

    def read(self, path):
        found = False
        for series in ElementTree.parse(path).iter("Series"):
            area = _AREA.fullmatch(series.get("REF_AREA", ""))
            if area is None:
                continue
            level, code = area.groups()
            form = {name: series.get(name) for name in _FORM}
            if form != _FORM:
                yield Rejection(area[0], f"Not a quarterly rate: {form}")
                continue
            found = True
            places = [(_SCHEMES[level], code)]
            if level == "D" and code in _OVERSEAS:
                places.append((_SCHEMES["R"], _OVERSEAS[code]))
            for scheme, place in places:
                yield from _read_series(series, scheme, place)
        if not found:
            yield Rejection("series", "The source no longer has the rates of the departments.")


def _read_series(series, scheme, code):
    label = series.get("TITLE_FR").split(" - ", 1)[-1]
    published_on = date.fromisoformat(series.get("LAST_UPDATE"))
    for figure in series.iter("Obs"):
        period, status = figure.get("TIME_PERIOD"), figure.get("OBS_STATUS")
        if status == "O":  # The source has no figure.
            continue
        key = f"{scheme}/{code}/{period}"
        try:
            yield PopulationRecord(
                key=key,
                country=code,
                scheme=scheme,
                label=label,
                valid=_quarter(period),
                value=Decimal(figure.get("OBS_VALUE")),
                status=STATUSES[status],
                population="Population active, moyenne du trimestre, corrigée des saisons",
                published_on=published_on,
            )
        except (InvalidOperation, KeyError, TypeError, ValueError) as error:
            yield Rejection(key, f"Unreadable figure: {error!r}")


def _quarter(period):
    match = _QUARTER.fullmatch(period)
    if match is None:
        raise ValueError(period)
    year, quarter = int(match[1]), int(match[2])
    start = date(year, 3 * quarter - 2, 1)
    end = date(year + 1, 1, 1) if quarter == 4 else date(year, 3 * quarter + 1, 1)
    return TemporalRange(start, end)
