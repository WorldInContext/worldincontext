"""Unemployment in the regions of a country. That of whole countries needs no code."""

from django_data_coverage.models import Authority

from worldincontext.configured.catalogue import get_descriptions
from worldincontext.figures.statistics import RED, DivisionStatistic, Statistic
from worldincontext.providers.bls_unemployment import StateUnemploymentProvider
from worldincontext.providers.eurostat_regions import EurostatUnemploymentProvider
from worldincontext.providers.insee_unemployment import InseeUnemploymentProvider

UNEMPLOYMENT = Statistic.from_description(get_descriptions()["world-bank-unemployment"], color=RED)


class FranceDivisionsUnemployment(DivisionStatistic):
    code = "insee-unemployment-divisions"
    name = "Chômage des régions et départements de France (Insee)"
    statistic = UNEMPLOYMENT
    provider = InseeUnemploymentProvider()
    needs = ("ign-france-divisions",)
    page = "https://www.insee.fr/fr/statistiques/series/102760732"


class GermanyDivisionsUnemployment(DivisionStatistic):
    code = "eurostat-unemployment-germany"
    name = "Chômage des Länder d'Allemagne (Eurostat)"
    statistic = UNEMPLOYMENT
    provider = EurostatUnemploymentProvider(
        counted="Population active de 15 à 74 ans, enquête sur les forces de travail",
        in_germany=True,
    )
    authority = Authority.INTERNATIONAL
    needs = ("bkg-germany-divisions",)
    page = EurostatUnemploymentProvider.site_url


class UnitedStatesUnemployment(DivisionStatistic):
    code = "bls-unemployment"
    name = "Chômage des États des États-Unis (BLS)"
    statistic = UNEMPLOYMENT
    provider = StateUnemploymentProvider()
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    page = StateUnemploymentProvider.site_url
