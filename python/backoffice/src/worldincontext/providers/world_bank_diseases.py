"""Diseases of every country, as the World Health Organization and UNAIDS estimate them.

The World Bank publishes these figures again under a licence that allows every use, unlike the
terms of the WHO.
"""

from dataclasses import replace
from decimal import Decimal

from .world_bank import WorldBankPopulationProvider

_HUNDREDTH = Decimal("0.01")


class WorldBankDiseaseProvider(WorldBankPopulationProvider):
    abstract = True

    def read(self, path):
        for record in super().read(path):
            yield replace(record, value=record.value.quantize(_HUNDREDTH), status="estimated")


def _address(indicator):
    return (
        f"https://api.worldbank.org/v2/country/all/indicator/{indicator}?format=json&per_page=30000"
    )


class TuberculosisProvider(WorldBankDiseaseProvider):
    name = "world_bank_tuberculosis"
    display_name = "World Bank, incidence of tuberculosis"
    site_url = "https://data.worldbank.org/indicator/SH.TBS.INCD"
    dataset_url = _address("SH.TBS.INCD")
    citation = (
        "The World Bank: World Development Indicators: Incidence of tuberculosis (SH.TBS.INCD), "
        "from the Global Tuberculosis Report of the World Health Organization"
    )
    counted = "Nouveaux cas et rechutes dans l'année, estimés par l'OMS"


class HivProvider(WorldBankDiseaseProvider):
    name = "world_bank_hiv"
    display_name = "World Bank, incidence of HIV"
    site_url = "https://data.worldbank.org/indicator/SH.HIV.INCD.TL.P3"
    dataset_url = _address("SH.HIV.INCD.TL.P3")
    citation = (
        "The World Bank: World Development Indicators: Incidence of HIV, all "
        "(SH.HIV.INCD.TL.P3), from the estimates of UNAIDS"
    )
    counted = "Nouvelles infections dans l'année parmi les personnes non infectées, selon l'Onusida"


class MalariaProvider(WorldBankDiseaseProvider):
    name = "world_bank_malaria"
    display_name = "World Bank, incidence of malaria"
    site_url = "https://data.worldbank.org/indicator/SH.MLR.INCD.P3"
    dataset_url = _address("SH.MLR.INCD.P3")
    citation = (
        "The World Bank: World Development Indicators: Incidence of malaria (SH.MLR.INCD.P3), "
        "from the World Health Organization"
    )
    counted = "Nouveaux cas dans l'année parmi la population exposée, estimés par l'OMS"
