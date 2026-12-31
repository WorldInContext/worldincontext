"""The sources of population. The official one of a country is its reference.

To add the official source of another country, write a provider that yields
``FigureRecord`` and a pipeline with ``official_for``. For the parts of a country, see
``DivisionPopulation``.
"""

from django_data_coverage.models import Authority, Role

from worldincontext.figures.pipelines import CityFigures, DivisionFigures, FigurePipeline
from worldincontext.geography.borders.setup import LEVELS
from worldincontext.providers.census import CensusPopulationProvider
from worldincontext.providers.census_divisions_population import CensusDivisionsPopulationProvider
from worldincontext.providers.census_places_population import CensusPlacesPopulationProvider
from worldincontext.providers.destatis import DestatisPopulationProvider
from worldincontext.providers.destatis_divisions import DestatisDivisionsProvider
from worldincontext.providers.destatis_gemeinden import DestatisGemeindenProvider
from worldincontext.providers.insee import InseePopulationProvider
from worldincontext.providers.insee_communes import InseeCommunesProvider
from worldincontext.providers.insee_divisions import InseeDivisionsProvider
from worldincontext.providers.united_nations import UnitedNationsPopulationProvider
from worldincontext.providers.world_bank import WorldBankPopulationProvider
from worldincontext.territories import ISO, WIKIDATA


class _Population:
    # Both exist from the start: see the migrations of worldincontext.configured.
    indicator = "population"
    unit = "person"


class PopulationPipeline(_Population, FigurePipeline):
    """The population of whole countries."""

    revision = 2  # A figure of 1 January covers the days until the next one.


class InseePopulation(PopulationPipeline):
    code = "insee-population"
    name = "Population de la France (Insee)"
    provider = InseePopulationProvider()
    authority = Authority.OFFICIAL
    official_for = (("FRA", ISO),)
    page = "https://www.insee.fr/fr/statistiques/serie/001641586"


class DestatisPopulation(PopulationPipeline):
    code = "destatis-population"
    name = "Population de l'Allemagne (Destatis)"
    provider = DestatisPopulationProvider()
    authority = Authority.OFFICIAL
    official_for = (("DEU", ISO), ("Q713750", WIKIDATA), ("Q16957", WIKIDATA))
    page = DestatisPopulationProvider.dataset_url


class CensusPopulation(PopulationPipeline):
    code = "census-population"
    name = "Population des États-Unis (Census Bureau)"
    provider = CensusPopulationProvider()
    authority = Authority.OFFICIAL
    official_for = (("USA", ISO),)
    page = CensusPopulationProvider.site_url


class WorldBankPopulation(PopulationPipeline):
    code = "world-bank-population"
    name = "Population de tous les pays (Banque mondiale)"
    provider = WorldBankPopulationProvider()
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = "https://data.worldbank.org/indicator/SP.POP.TOTL"


class UnitedNationsPopulation(PopulationPipeline):
    code = "un-population"
    name = "Population de tous les pays et territoires (ONU)"
    provider = UnitedNationsPopulationProvider()
    refresh_every = None  # The edition is chosen in the provider.
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    # After the World Bank, which prefers the figures of the national offices when it can.
    position = 1
    page = UnitedNationsPopulationProvider.site_url


class DivisionPopulation(_Population, DivisionFigures):
    """The population of the parts of one country, from its administration."""


class FranceDivisionsPopulation(DivisionPopulation):
    code = "insee-divisions-population"
    name = "Population des régions et départements de France (Insee)"
    provider = InseeDivisionsProvider()
    needs = ("ign-france-divisions",)
    page = "https://www.insee.fr/fr/statistiques/8721456"


class GermanyDivisionsPopulation(DivisionPopulation):
    code = "destatis-divisions-population"
    name = "Population des Länder et Kreise d'Allemagne (Destatis)"
    provider = DestatisDivisionsProvider()
    needs = ("bkg-germany-divisions",)
    page = DestatisDivisionsProvider.documentation_url


class UnitedStatesDivisionsPopulation(DivisionPopulation):
    code = "census-divisions-population"
    name = "Population des États et comtés des États-Unis (Census Bureau)"
    provider = CensusDivisionsPopulationProvider()
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    page = CensusDivisionsPopulationProvider.site_url


class CityPopulation(_Population, CityFigures):
    """The population of the municipalities of one country."""


class FranceCommunesPopulation(CityPopulation):
    code = "insee-communes-population"
    name = "Population des communes de France (Insee)"
    provider = InseeCommunesProvider()
    has_present_codes = True
    counted_within_present = LEVELS[3]
    needs = ("ign-france-communes",)
    page = "https://catalogue-donnees.insee.fr/fr/catalogue/recherche/DS_POPULATIONS_HISTORIQUES"


class GermanyGemeindenPopulation(CityPopulation):
    code = "destatis-gemeinden-population"
    name = "Population des Gemeinden d'Allemagne (Destatis)"
    provider = DestatisGemeindenProvider()
    needs = ("bkg-germany-gemeinden",)
    page = DestatisGemeindenProvider.documentation_url


class UnitedStatesPlacesPopulation(CityPopulation):
    code = "census-places-population"
    name = "Population des villes des États-Unis (Census Bureau)"
    provider = CensusPlacesPopulationProvider()
    has_present_codes = True
    needs = ("census-united-states-places",)
    page = CensusPlacesPopulationProvider.site_url
