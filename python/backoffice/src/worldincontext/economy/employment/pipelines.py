"""Unemployment in the regions of a country. That of whole countries needs no code."""

from django_data_coverage.models import Authority

from worldincontext.providers.bls_unemployment import StateUnemploymentProvider
from worldincontext.providers.eurostat_regions import EurostatUnemploymentProvider
from worldincontext.providers.insee_unemployment import InseeUnemploymentProvider
from worldincontext.society.safety.pipelines import DivisionSociety, Statistic

UNEMPLOYMENT = Statistic.from_catalogue("world-bank-unemployment")


class FranceDivisionsUnemployment(DivisionSociety):
    code = "insee-unemployment-divisions"
    name = "Chômage des régions et départements de France (Insee)"
    statistic = UNEMPLOYMENT
    provider = InseeUnemploymentProvider()
    needs = ("ign-france-divisions",)
    page = "https://www.insee.fr/fr/statistiques/series/102760732"


class GermanyDivisionsUnemployment(DivisionSociety):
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


class UnitedStatesUnemployment(DivisionSociety):
    code = "bls-unemployment"
    name = "Chômage des États des États-Unis (BLS)"
    statistic = UNEMPLOYMENT
    provider = StateUnemploymentProvider()
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    page = StateUnemploymentProvider.site_url
