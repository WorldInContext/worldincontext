"""Crime, in the countries and in their regions.

Most figures of society by country need no code: see ``configured/catalogue``. Those here come
from sources that are more than a table by country. To add one, write a provider that yields
``FigureRecord`` with a rate, then a pipeline here.
"""

from functools import partial

from django_data_coverage.models import Authority, Role

from worldincontext.configured.catalogue import get_descriptions
from worldincontext.figures.statistics import (
    RED,
    CountryStatistic,
    DivisionStatistic,
    Statistic,
)
from worldincontext.providers.cdc_homicides import HomicidesProvider
from worldincontext.providers.eurostat_regions import EurostatCrimeProvider
from worldincontext.providers.ssmsi import RecordedCrimeProvider
from worldincontext.territories import ISO
from worldincontext.themes import SECURITY

_FACTS = ("recorded-crimes-per-100000", "faits pour 100 000 habitants", "")
_VICTIMS = ("recorded-victims-per-100000", "victimes pour 100 000 habitants", "")
_UNREPORTED = "Un chiffre bas peut vouloir dire que peu de victimes portent plainte."
_ONLY_FRANCE = "Pour la France seulement : chaque pays compte autrement."

_Crime = partial(Statistic, theme=SECURITY, color=RED)
HOMICIDES = Statistic.from_description(get_descriptions()["world-bank-homicide-rate"], color=RED)
ROBBERIES = _Crime(
    "robberies",
    "Vols avec violence",
    "Vols avec violence, menace ou arme enregistrés par la police dans l'année, là où ils ont eu "
    f"lieu. {_UNREPORTED}",
    _FACTS,
    "10 25 50 100 200 400",
    113,
)
BURGLARIES = _Crime(
    "burglaries",
    "Cambriolages de logements",
    "Cambriolages de logements enregistrés par la police dans l'année, là où ils ont eu lieu. "
    "Chaque pays a sa façon de compter les tentatives, les caves et les garages.",
    _FACTS,
    "25 50 100 200 300 400",
    114,
)
VEHICLE_THEFTS = _Crime(
    "vehicle-thefts",
    "Vols de véhicules",
    "Vols de véhicules à moteur enregistrés par la police dans l'année, là où ils ont eu lieu.",
    _FACTS,
    "10 25 50 100 200 300",
    115,
)
FAMILY_VIOLENCE = _Crime(
    "family-violence",
    "Violences physiques dans la famille",
    f"Victimes enregistrées par la police et la gendarmerie dans l'année. {_UNREPORTED} Une hausse "
    f"peut venir de plaintes plus nombreuses. {_ONLY_FRANCE}",
    _VICTIMS,
    "100 200 300 400 500 600",
    116,
)
OTHER_VIOLENCE = _Crime(
    "other-violence",
    "Violences physiques hors de la famille",
    f"Victimes enregistrées par la police et la gendarmerie dans l'année. {_UNREPORTED} "
    f"{_ONLY_FRANCE}",
    _VICTIMS,
    "150 200 250 300 400 600",
    117,
)
SEXUAL_VIOLENCE = _Crime(
    "sexual-violence",
    "Violences sexuelles",
    f"Victimes enregistrées par la police et la gendarmerie dans l'année. {_UNREPORTED} Une hausse "
    f"peut venir de plaintes plus nombreuses. {_ONLY_FRANCE}",
    _VICTIMS,
    "50 100 150 200 250 300",
    118,
)
SCAMS = _Crime(
    "scams",
    "Escroqueries",
    "Victimes d'escroqueries et de fraudes aux moyens de paiement enregistrées par la police et "
    f"la gendarmerie dans l'année. {_UNREPORTED} {_ONLY_FRANCE}",
    _VICTIMS,
    "200 300 400 500 700 900",
    119,
)


# France: the ministry of the Interior and Insee

_RECORDED_FACTS = "Faits enregistrés par la police et la gendarmerie"
_RECORDED_VICTIMS = "Victimes enregistrées par la police et la gendarmerie"


class FranceCrime(CountryStatistic):
    authority = Authority.OFFICIAL
    official_for = (("FRA", ISO),)
    page = RecordedCrimeProvider.site_url


class FranceDivisionsCrime(DivisionStatistic):
    needs = ("ign-france-divisions",)
    page = RecordedCrimeProvider.site_url


class FranceDivisionsHomicides(FranceDivisionsCrime):
    # Not for the whole country: the map compares the countries with the figures of the UN.
    code = "ssmsi-homicides-divisions"
    name = "Homicides par région et département de France (ministère de l'Intérieur)"
    statistic = HOMICIDES
    provider = RecordedCrimeProvider("Homicides", counted=_RECORDED_VICTIMS)


class FranceDivisionsRobberies(FranceDivisionsCrime):
    code = "ssmsi-robberies-divisions"
    name = "Vols avec violence par région et département de France (ministère de l'Intérieur)"
    statistic = ROBBERIES
    provider = RecordedCrimeProvider(
        "Vols avec armes", "Vols violents sans arme", counted=_RECORDED_FACTS
    )


class FranceDivisionsBurglaries(FranceDivisionsCrime):
    code = "ssmsi-burglaries-divisions"
    name = "Cambriolages par région et département de France (ministère de l'Intérieur)"
    statistic = BURGLARIES
    provider = RecordedCrimeProvider("Cambriolages de logement", counted=_RECORDED_FACTS)


class FranceDivisionsVehicleThefts(FranceDivisionsCrime):
    code = "ssmsi-vehicle-thefts-divisions"
    name = "Vols de véhicules par région et département de France (ministère de l'Intérieur)"
    statistic = VEHICLE_THEFTS
    provider = RecordedCrimeProvider(
        "Vols de véhicule", counted="Véhicules volés, enregistrés par la police et la gendarmerie"
    )


class FranceFamilyViolence(FranceCrime):
    code = "ssmsi-family-violence"
    name = "Violences dans la famille en France (ministère de l'Intérieur)"
    statistic = FAMILY_VIOLENCE
    provider = RecordedCrimeProvider(
        "Violences physiques intrafamiliales", counted=_RECORDED_VICTIMS, whole_country=True
    )


class FranceDivisionsFamilyViolence(FranceDivisionsCrime):
    code = "ssmsi-family-violence-divisions"
    name = "Violences dans la famille par région et département (ministère de l'Intérieur)"
    statistic = FAMILY_VIOLENCE
    provider = RecordedCrimeProvider(
        "Violences physiques intrafamiliales", counted=_RECORDED_VICTIMS
    )


class FranceOtherViolence(FranceCrime):
    code = "ssmsi-other-violence"
    name = "Violences hors de la famille en France (ministère de l'Intérieur)"
    statistic = OTHER_VIOLENCE
    provider = RecordedCrimeProvider(
        "Violences physiques hors cadre familial", counted=_RECORDED_VICTIMS, whole_country=True
    )


class FranceDivisionsOtherViolence(FranceDivisionsCrime):
    code = "ssmsi-other-violence-divisions"
    name = "Violences hors de la famille par région et département (ministère de l'Intérieur)"
    statistic = OTHER_VIOLENCE
    provider = RecordedCrimeProvider(
        "Violences physiques hors cadre familial", counted=_RECORDED_VICTIMS
    )


class FranceSexualViolence(FranceCrime):
    code = "ssmsi-sexual-violence"
    name = "Violences sexuelles en France (ministère de l'Intérieur)"
    statistic = SEXUAL_VIOLENCE
    provider = RecordedCrimeProvider(
        "Violences sexuelles", counted=_RECORDED_VICTIMS, whole_country=True
    )


class FranceDivisionsSexualViolence(FranceDivisionsCrime):
    code = "ssmsi-sexual-violence-divisions"
    name = "Violences sexuelles par région et département (ministère de l'Intérieur)"
    statistic = SEXUAL_VIOLENCE
    provider = RecordedCrimeProvider("Violences sexuelles", counted=_RECORDED_VICTIMS)


class FranceScams(FranceCrime):
    code = "ssmsi-scams"
    name = "Escroqueries en France (ministère de l'Intérieur)"
    statistic = SCAMS
    provider = RecordedCrimeProvider(
        "Escroqueries et fraudes aux moyens de paiement",
        counted=_RECORDED_VICTIMS,
        whole_country=True,
    )


class FranceDivisionsScams(FranceDivisionsCrime):
    code = "ssmsi-scams-divisions"
    name = "Escroqueries par région et département (ministère de l'Intérieur)"
    statistic = SCAMS
    provider = RecordedCrimeProvider(
        "Escroqueries et fraudes aux moyens de paiement", counted=_RECORDED_VICTIMS
    )


# Europe and Germany: Eurostat

_RECORDED_BY_POLICE = "Faits enregistrés par la police, classés de la même façon dans chaque pays"
_ROBBERY, _BURGLARY, _VEHICLE_THEFT = "ICCS0401", "ICCS05012", "ICCS050211"


class EuropeCrime(CountryStatistic):
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = EurostatCrimeProvider.site_url


class GermanyDivisionsCrime(DivisionStatistic):
    authority = Authority.INTERNATIONAL
    needs = ("bkg-germany-divisions",)
    page = EurostatCrimeProvider.site_url


class EuropeRobberies(EuropeCrime):
    code = "eurostat-robberies"
    name = "Vols avec violence des pays d'Europe (Eurostat)"
    statistic = ROBBERIES
    provider = EurostatCrimeProvider(_ROBBERY, counted=_RECORDED_BY_POLICE)


class EuropeBurglaries(EuropeCrime):
    code = "eurostat-burglaries"
    name = "Cambriolages des pays d'Europe (Eurostat)"
    statistic = BURGLARIES
    provider = EurostatCrimeProvider(_BURGLARY, counted=_RECORDED_BY_POLICE)


class EuropeVehicleThefts(EuropeCrime):
    code = "eurostat-vehicle-thefts"
    name = "Vols de véhicules des pays d'Europe (Eurostat)"
    statistic = VEHICLE_THEFTS
    provider = EurostatCrimeProvider(_VEHICLE_THEFT, counted=_RECORDED_BY_POLICE)


class GermanyDivisionsHomicides(GermanyDivisionsCrime):
    code = "eurostat-homicides-germany"
    name = "Homicides des Länder et Kreise d'Allemagne (Eurostat)"
    statistic = HOMICIDES
    provider = EurostatCrimeProvider("ICCS0101", counted=_RECORDED_BY_POLICE, in_germany=True)


class GermanyDivisionsRobberies(GermanyDivisionsCrime):
    code = "eurostat-robberies-germany"
    name = "Vols avec violence des Länder et Kreise d'Allemagne (Eurostat)"
    statistic = ROBBERIES
    provider = EurostatCrimeProvider(_ROBBERY, counted=_RECORDED_BY_POLICE, in_germany=True)


class GermanyDivisionsBurglaries(GermanyDivisionsCrime):
    code = "eurostat-burglaries-germany"
    name = "Cambriolages des Länder et Kreise d'Allemagne (Eurostat)"
    statistic = BURGLARIES
    provider = EurostatCrimeProvider(_BURGLARY, counted=_RECORDED_BY_POLICE, in_germany=True)


class GermanyDivisionsVehicleThefts(GermanyDivisionsCrime):
    code = "eurostat-vehicle-thefts-germany"
    name = "Vols de véhicules des Länder et Kreise d'Allemagne (Eurostat)"
    statistic = VEHICLE_THEFTS
    provider = EurostatCrimeProvider(_VEHICLE_THEFT, counted=_RECORDED_BY_POLICE, in_germany=True)


# United States: the health agency


class UnitedStatesHomicides(DivisionStatistic):
    code = "cdc-homicides"
    name = "Homicides des États et comtés des États-Unis (CDC)"
    statistic = HOMICIDES
    provider = HomicidesProvider()
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    page = HomicidesProvider.site_url
