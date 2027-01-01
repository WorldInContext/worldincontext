"""Tourism: how many visitors come, what they spend, where they sleep and what they visit.

The number of visitors of every country needs no code: see ``configured/catalogue``. Here are the
administrations that publish their own. The places that they visit are infrastructures: see
``networks/infrastructures``.

The administration of a country comes first, then a neutral source such as Eurostat. To add a
country, write a provider that yields ``FigureRecord``, then a pipeline here with
``official_for``, or a ``DivisionStatistic`` for its regions.
"""

from functools import partial

from django_data_coverage.models import Authority, Role

from worldincontext.configured.catalogue import get_descriptions
from worldincontext.figures.places import PlaceFigures
from worldincontext.figures.statistics import CountryStatistic, DivisionStatistic, Statistic
from worldincontext.providers.eurostat_regions import EurostatNightsProvider
from worldincontext.providers.french_monuments import NationalMonumentVisitsProvider
from worldincontext.providers.french_museums import FrenchMuseumVisitsProvider
from worldincontext.providers.ine_tourism import IneArrivalsProvider
from worldincontext.providers.insee_tourism import CAMPSITES, HOTELS, InseeNightsProvider
from worldincontext.providers.national_park_service import ParkVisitsProvider
from worldincontext.providers.statcan_tourism import StatCanArrivalsProvider
from worldincontext.providers.wikidata_monuments import WikidataMonumentVisitsProvider
from worldincontext.providers.world_bank import WorldBankTravelProvider
from worldincontext.territories import ISO
from worldincontext.themes import TOURISM

_PER_RESIDENT = ("nights-per-resident", "nuits par habitant", "")

_Tourism = partial(Statistic, theme=TOURISM)
ARRIVALS = Statistic.from_description(get_descriptions()["world-bank-tourist-arrivals"])
SPENDING = _Tourism(
    "tourist-spending",
    "Dépenses des visiteurs étrangers",
    "Ce que les voyageurs venus d'un autre pays achètent sur place dans l'année : hôtel, repas, "
    "achats. Le billet d'avion n'y est pas. Les voyages d'affaires et les soins y sont.",
    ("current-us-dollar", "dollars américains courants", "$ US"),
    "100000000 500000000 2000000000 5000000000 20000000000 50000000000",
    171,
)
SHARE_OF_GDP = _Tourism(
    "tourist-spending-gdp",
    "Poids des visiteurs étrangers dans l'économie",
    "Dépenses des voyageurs venus d'un autre pays, comparées au produit intérieur brut (PIB). Les "
    "vacances des habitants dans leur propre pays n'y sont pas.",
    ("percent-gdp", "pour cent du PIB", "% du PIB"),
    "0.5 1 2 4 8 20",
    172,
    decimals=1,
)
HOTEL_NIGHTS = _Tourism(
    "hotel-nights",
    "Nuits à l'hôtel par habitant",
    "Nuits passées à l'hôtel dans l'année par tous les clients, du pays ou d'ailleurs, divisées "
    "par le nombre d'habitants du lieu. Deux personnes dans une chambre comptent pour deux nuits.",
    _PER_RESIDENT,
    "1 2 3 5 8 15",
    173,
    decimals=1,
)
CAMPSITE_NIGHTS = _Tourism(
    "campsite-nights",
    "Nuits au camping par habitant",
    "Nuits passées au camping par tous les clients, du pays ou d'ailleurs, divisées par le nombre "
    "d'habitants du lieu. Les régions et départements de France ne comptent que d'avril à "
    "septembre, les pays et les Länder toute l'année.",
    _PER_RESIDENT,
    "0.1 0.5 1 2 5 10",
    174,
    decimals=1,
)

_VISITS = ("visit", "visites", "")
MUSEUM_VISITS = _Tourism(
    "museum-visits",
    "Visites des musées",
    "Entrées de l'année dans les « musées de France », payantes ou gratuites. Une personne qui "
    "vient deux fois compte deux fois. Un musée fermé pour travaux, ou qui n'a pas répondu, manque "
    "dans le total de son département et de sa région.",
    _VISITS,
    "50000 200000 500000 1000000 3000000 10000000",
    175,
)
PARK_VISITS = _Tourism(
    "park-visits",
    "Visites des parcs nationaux",
    "Entrées de l'année pour le loisir. Une personne qui vient deux fois compte deux fois. Sur "
    "une route ou une place ouverte à tous, le nombre est une estimation.",
    _VISITS,
    "50000 200000 500000 1000000 3000000 10000000",
    176,
)
MONUMENT_VISITS = _Tourism(
    "monument-visits",
    "Visites des monuments et châteaux",
    "Entrées de l'année, payantes ou gratuites. Une personne qui vient deux fois compte deux fois. "
    "Dans un lieu ouvert à tous, comme une église, le nombre est une estimation.",
    _VISITS,
    "20000 50000 200000 500000 1000000 5000000",
    177,
)

# The world: the balance of payments


class WorldSpending(CountryStatistic):
    authority = Authority.INTERNATIONAL
    page = WorldBankTravelProvider.site_url


class WorldTouristSpending(WorldSpending):
    code = "world-bank-tourist-spending"
    name = "Dépenses des visiteurs étrangers de tous les pays (Banque mondiale)"
    statistic = SPENDING
    provider = WorldBankTravelProvider(counted="Services vendus aux voyageurs étrangers")


class WorldTouristSpendingInGdp(WorldSpending):
    code = "world-bank-tourist-spending-gdp"
    name = "Poids des visiteurs étrangers dans l'économie (Banque mondiale)"
    statistic = SHARE_OF_GDP
    provider = WorldBankTravelProvider(
        counted="Services vendus aux voyageurs étrangers, rapportés au PIB", in_gdp=True
    )


# France: Insee

_HOTELS_OF_FRANCE = "Hôtels, toute l'année"


class FranceHotelNights(CountryStatistic):
    code = "insee-hotel-nights"
    name = "Nuits à l'hôtel en France (Insee)"
    statistic = HOTEL_NIGHTS
    provider = InseeNightsProvider(HOTELS, counted=_HOTELS_OF_FRANCE, whole_country=True)
    authority = Authority.OFFICIAL
    official_for = (("FRA", ISO),)
    page = InseeNightsProvider.site_url


class FranceDivisionsNights(DivisionStatistic):
    needs = ("ign-france-divisions",)
    page = InseeNightsProvider.site_url


class FranceDivisionsHotelNights(FranceDivisionsNights):
    code = "insee-hotel-nights-divisions"
    name = "Nuits à l'hôtel par région et département de France (Insee)"
    statistic = HOTEL_NIGHTS
    provider = InseeNightsProvider(HOTELS, counted=_HOTELS_OF_FRANCE)


class FranceDivisionsCampsiteNights(FranceDivisionsNights):
    # Not for the whole country: Insee leaves out the overseas and the winter.
    code = "insee-campsite-nights-divisions"
    name = "Nuits au camping par région et département de France (Insee)"
    statistic = CAMPSITE_NIGHTS
    provider = InseeNightsProvider(CAMPSITES, counted="Campings, d'avril à septembre")


# Europe and Germany: Eurostat


class EuropeNights(CountryStatistic):
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = EurostatNightsProvider.site_url


class GermanyDivisionsNights(DivisionStatistic):
    authority = Authority.INTERNATIONAL
    needs = ("bkg-germany-divisions",)
    page = EurostatNightsProvider.site_url


class EuropeHotelNights(EuropeNights):
    code = "eurostat-hotel-nights"
    name = "Nuits à l'hôtel des pays d'Europe (Eurostat)"
    statistic = HOTEL_NIGHTS
    provider = EurostatNightsProvider(HOTELS, counted="Hôtels, toute l'année")


class EuropeCampsiteNights(EuropeNights):
    code = "eurostat-campsite-nights"
    name = "Nuits au camping des pays d'Europe (Eurostat)"
    statistic = CAMPSITE_NIGHTS
    provider = EurostatNightsProvider(CAMPSITES, counted="Campings, toute l'année")


class GermanyDivisionsHotelNights(GermanyDivisionsNights):
    code = "eurostat-hotel-nights-germany"
    name = "Nuits à l'hôtel des Länder d'Allemagne (Eurostat)"
    statistic = HOTEL_NIGHTS
    provider = EurostatNightsProvider(HOTELS, counted="Hôtels, toute l'année", in_germany=True)


class GermanyDivisionsCampsiteNights(GermanyDivisionsNights):
    code = "eurostat-campsite-nights-germany"
    name = "Nuits au camping des Länder d'Allemagne (Eurostat)"
    statistic = CAMPSITE_NIGHTS
    provider = EurostatNightsProvider(CAMPSITES, counted="Campings, toute l'année", in_germany=True)


# Spain: INE


class SpainArrivals(CountryStatistic):
    code = "ine-tourist-arrivals"
    name = "Touristes venus de l'étranger en Espagne (INE)"
    statistic = ARRIVALS
    provider = IneArrivalsProvider()
    authority = Authority.OFFICIAL
    official_for = (("ESP", ISO),)
    page = IneArrivalsProvider.site_url


# Canada: Statistics Canada


class CanadaArrivals(CountryStatistic):
    code = "statcan-tourist-arrivals"
    name = "Touristes venus de l'étranger au Canada (Statistique Canada)"
    statistic = ARRIVALS
    provider = StatCanArrivalsProvider()
    authority = Authority.OFFICIAL
    official_for = (("CAN", ISO),)
    page = StatCanArrivalsProvider.site_url


# The places that people visit


class PlaceVisits(PlaceFigures):
    authority = Authority.OFFICIAL

    @property
    def page(self):
        return self.provider.site_url


class EachMuseumVisits(PlaceVisits):
    code = "french-museum-visits-each"
    name = "Visites de chaque musée de France (ministère de la Culture)"
    statistic = MUSEUM_VISITS
    places = "french-museums"
    provider = FrenchMuseumVisitsProvider(by_museum=True)


class DivisionMuseumVisits(DivisionStatistic):
    code = "french-museum-visits"
    name = "Visites des musées des régions et départements de France (ministère de la Culture)"
    statistic = MUSEUM_VISITS
    needs = ("ign-france-divisions",)
    provider = FrenchMuseumVisitsProvider(by_museum=False)
    page = FrenchMuseumVisitsProvider.site_url


class EachParkVisits(PlaceVisits):
    code = "nps-park-visits-each"
    name = "Visites de chaque parc national des États-Unis (National Park Service)"
    statistic = PARK_VISITS
    places = "nps-parks"
    provider = ParkVisitsProvider()


class NationalMonumentVisits(PlaceVisits):
    code = "french-national-monument-visits"
    name = "Visites de chaque monument national de France (ministère de la Culture)"
    statistic = MONUMENT_VISITS
    places = "french-national-monuments"
    provider = NationalMonumentVisitsProvider()


class OtherMonumentVisits(PlaceVisits):
    code = "wikidata-monument-visits"
    name = "Visites des autres monuments de France (Wikidata)"
    statistic = MONUMENT_VISITS
    places = "wikidata-monuments"
    provider = WikidataMonumentVisitsProvider()
    authority = Authority.COMMUNITY
