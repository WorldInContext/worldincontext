"""Tourism: what the visitors spend in a country, and the nights they spend in its regions.

The number of visitors of each country needs no code: see ``configured/catalogue``.

The administration of a country comes first, then a neutral source such as Eurostat. To add a
country, write a provider that yields ``FigureRecord``, then a pipeline here with
``official_for``, or a ``DivisionStatistic`` for its regions.
"""

from functools import partial

from django_data_coverage.models import Authority, Role

from worldincontext.figures.statistics import CountryStatistic, DivisionStatistic, Statistic
from worldincontext.providers.eurostat_regions import EurostatNightsProvider
from worldincontext.providers.insee_tourism import CAMPSITES, HOTELS, InseeNightsProvider
from worldincontext.providers.world_bank import WorldBankTravelProvider
from worldincontext.territories import ISO
from worldincontext.themes import TOURISM

_PER_RESIDENT = ("nights-per-resident", "nuits par habitant", "")

_Tourism = partial(Statistic, theme=TOURISM)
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
