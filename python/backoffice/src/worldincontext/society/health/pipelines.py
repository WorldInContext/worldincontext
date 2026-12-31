"""The sources of public health. Each gives one disease for one level of territory.

To add one, write a provider that yields ``FigureRecord`` with a rate, not a number of cases:
the map would otherwise only show where many people live.
"""

from datetime import timedelta
from functools import partial

from django_data_coverage.models import Authority, Role

from worldincontext.figures.pipelines import DivisionFigures
from worldincontext.figures.statistics import RED, Statistic, StatisticPipeline
from worldincontext.providers import johns_hopkins, robert_koch, sante_publique_france
from worldincontext.providers.world_bank_diseases import (
    HivProvider,
    MalariaProvider,
    TuberculosisProvider,
)
from worldincontext.territories import ISO
from worldincontext.themes import HEALTH

_Disease = partial(Statistic, theme=HEALTH, decimals=1, color=RED)
#: It comes in waves, sometimes in few countries: an old figure says nothing of today, and a
#: territory without any is not a gap to fill.
_Epidemic = partial(_Disease, keeps_last=False)
COVID_CASES = _Epidemic(
    "covid-19-cases",
    "Covid-19 : cas déclarés par mois",
    "Cas confirmés et déclarés dans le mois. Il y en a eu plus : tout dépend du nombre de tests, "
    "qui a beaucoup baissé à partir de 2022.",
    ("cases-per-100000", "cas pour 100 000 habitants", ""),
    "10 100 500 1000 3000 10000",
    60,
)
COVID_DEATHS = _Epidemic(
    "covid-19-deaths",
    "Covid-19 : décès déclarés par mois",
    "Décès attribués au Covid-19 et déclarés dans le mois. Chaque pays a sa façon de compter.",
    ("deaths-per-100000", "décès pour 100 000 habitants", ""),
    "0.5 2 5 10 20 40",
    61,
)
INFLUENZA = _Epidemic(
    "influenza-cases",
    "Grippe : cas déclarés par semaine",
    "Cas confirmés en laboratoire et déclarés dans la semaine, une petite partie des malades.",
    ("cases-per-100000", "cas pour 100 000 habitants", ""),
    "0.5 2 5 10 25 50",
    62,
)
TUBERCULOSIS = _Disease(
    "tuberculosis-incidence",
    "Tuberculose : nouveaux cas par an",
    "Nouveaux cas et rechutes dans l'année, estimés par l'Organisation mondiale de la santé.",
    ("cases-per-100000", "cas pour 100 000 habitants", ""),
    "10 25 50 100 200 400",
    63,
)
HIV = _Disease(
    "hiv-incidence",
    "VIH : nouvelles infections par an",
    "Nouvelles infections dans l'année, estimées par l'Onusida.",
    ("infections-per-1000", "infections pour 1 000 personnes non infectées", ""),
    "0.05 0.1 0.25 0.5 1 5",
    64,
    decimals=2,
)
MALARIA = _Disease(
    "malaria-incidence",
    "Paludisme : nouveaux cas par an",
    "Nouveaux cas dans l'année, estimés par l'Organisation mondiale de la santé, là où la maladie "
    "se transmet.",
    ("cases-per-1000-at-risk", "cas pour 1 000 personnes exposées", ""),
    "1 10 50 100 200 300",
    65,
)


class HealthPipeline(StatisticPipeline):
    followed_by = ("missing-data",)

    @property
    def is_expected_everywhere(self):
        return self.statistic.keeps_last  # Not an epidemic.


class CountryHealth(HealthPipeline):
    """A disease in whole countries."""

    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION


class DivisionHealth(HealthPipeline, DivisionFigures):
    """A disease in the parts of a country, such as its regions and departments."""


# Covid-19


class WorldCovidCases(CountryHealth):
    code = "johns-hopkins-covid-cases"
    name = "Covid-19, cas de tous les pays (Johns Hopkins)"
    statistic = COVID_CASES
    provider = johns_hopkins.CountryCasesProvider()
    authority = Authority.COMMUNITY
    refresh_every = None  # The count stopped in March 2023.
    page = provider.site_url


class WorldCovidDeaths(CountryHealth):
    code = "johns-hopkins-covid-deaths"
    name = "Covid-19, décès de tous les pays (Johns Hopkins)"
    statistic = COVID_DEATHS
    provider = johns_hopkins.CountryDeathsProvider()
    authority = Authority.COMMUNITY
    refresh_every = None
    page = provider.site_url


class UnitedStatesCovidCases(DivisionHealth):
    code = "johns-hopkins-covid-cases-united-states"
    name = "Covid-19, cas des États et comtés des États-Unis (Johns Hopkins)"
    statistic = COVID_CASES
    provider = johns_hopkins.UnitedStatesCasesProvider()
    authority = Authority.COMMUNITY
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    refresh_every = None
    page = provider.site_url


class UnitedStatesCovidDeaths(DivisionHealth):
    code = "johns-hopkins-covid-deaths-united-states"
    name = "Covid-19, décès des États et comtés des États-Unis (Johns Hopkins)"
    statistic = COVID_DEATHS
    provider = johns_hopkins.UnitedStatesDeathsProvider()
    authority = Authority.COMMUNITY
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    refresh_every = None
    page = provider.site_url


class FranceCovidCases(CountryHealth):
    code = "spf-covid-cases"
    name = "Covid-19, cas de la France (Santé publique France)"
    statistic = COVID_CASES
    provider = sante_publique_france.CountryCasesProvider()
    authority = Authority.OFFICIAL
    support = Role.ENRICHMENT
    official_for = (("FRA", ISO),)
    refresh_every = None  # The files stopped in June 2023.
    page = provider.site_url


class FranceDivisionsCovidCases(DivisionHealth):
    code = "spf-covid-cases-divisions"
    name = "Covid-19, cas des régions et départements de France (Santé publique France)"
    statistic = COVID_CASES
    provider = sante_publique_france.DivisionCasesProvider()
    needs = ("ign-france-divisions",)
    refresh_every = None
    page = provider.site_url


class FranceDivisionsCovidDeaths(DivisionHealth):
    # Not imported for the whole country: without the nursing homes, it cannot be compared.
    code = "spf-covid-deaths-divisions"
    name = "Covid-19, décès à l'hôpital des régions et départements (Santé publique France)"
    statistic = COVID_DEATHS
    provider = sante_publique_france.DivisionDeathsProvider()
    needs = ("ign-france-divisions",)
    refresh_every = None
    page = provider.site_url


class GermanyCovidCases(CountryHealth):
    code = "rki-covid-cases"
    name = "Covid-19, cas de l'Allemagne (Robert Koch-Institut)"
    statistic = COVID_CASES
    provider = robert_koch.CountryCasesProvider()
    authority = Authority.OFFICIAL
    support = Role.ENRICHMENT
    official_for = (("DEU", ISO),)
    keep_files = 1
    page = provider.site_url


class GermanyDivisionsCovidCases(DivisionHealth):
    code = "rki-covid-cases-divisions"
    name = "Covid-19, cas des Länder et Kreise d'Allemagne (Robert Koch-Institut)"
    statistic = COVID_CASES
    provider = robert_koch.DivisionCasesProvider()
    needs = ("bkg-germany-divisions",)
    refresh_every = timedelta(days=7)
    keep_files = 1
    page = provider.site_url


# Influenza


class GermanyInfluenza(CountryHealth):
    code = "rki-influenza"
    name = "Grippe, cas de l'Allemagne (Robert Koch-Institut)"
    statistic = INFLUENZA
    provider = robert_koch.CountryInfluenzaProvider()
    authority = Authority.OFFICIAL
    support = Role.ENRICHMENT
    official_for = (("DEU", ISO),)
    page = provider.site_url


class GermanyDivisionsInfluenza(DivisionHealth):
    code = "rki-influenza-divisions"
    name = "Grippe, cas des Länder d'Allemagne (Robert Koch-Institut)"
    statistic = INFLUENZA
    provider = robert_koch.DivisionInfluenzaProvider()
    needs = ("bkg-germany-divisions",)
    refresh_every = timedelta(days=7)
    page = provider.site_url


# Every country, once a year


class Tuberculosis(CountryHealth):
    code = "world-bank-tuberculosis"
    name = "Tuberculose de tous les pays (OMS, par la Banque mondiale)"
    statistic = TUBERCULOSIS
    provider = TuberculosisProvider()
    page = provider.site_url


class Hiv(CountryHealth):
    code = "world-bank-hiv"
    name = "VIH de tous les pays (Onusida, par la Banque mondiale)"
    statistic = HIV
    provider = HivProvider()
    page = provider.site_url


class Malaria(CountryHealth):
    code = "world-bank-malaria"
    name = "Paludisme de tous les pays (OMS, par la Banque mondiale)"
    statistic = MALARIA
    provider = MalariaProvider()
    page = provider.site_url
