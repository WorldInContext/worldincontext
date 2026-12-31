"""The climate of each territory: measured, then projected.

The sources give grids that cover the world. The figure of a territory is the mean of the cells
that it covers, so every territory with an outline has one, whatever its country. To add a measure
of the same portal, add a class of a few lines. The README says what the figures mean.
"""

from datetime import date, timedelta
from decimal import Decimal
from functools import partial

import numpy as np
from data_bridge import Fact, Rejection
from django_data_coverage.models import Authority
from django_indicators.loading import ObservationFact
from django_indicators.models import ObservationStatus
from django_temporal_core import TemporalRange

from worldincontext.figures.statistics import Statistic, StatisticPipeline
from worldincontext.nature.climate.grid import ONE_DEGREE, QUARTER_DEGREE, mean
from worldincontext.nature.climate.places import get_levels, get_outlines
from worldincontext.nature.climate.sea import Ocean
from worldincontext.providers.climate_portal import (
    Layer,
    ObservedClimateProvider,
    ProjectedClimateProvider,
    SeaLevelProvider,
)
from worldincontext.territories import CITY, DIVISION, KIND, LEVEL
from worldincontext.themes import CLIMATE

#: The years averaged for a city: the present reference of the World Meteorological Organization.
NORMAL = (1991, 2020)
_BLUE, _RED, _BROWN = "#1F6FB5", "#C0392B", "#8A5A1C"
#: On both sides of zero, the palest blue would be that of the sea.
_PURPLE, _GREEN = "#6C3FA0", "#1E7B4F"
_CELLS = "sur les dernières limites du territoire (mailles de 0,25°, 28 km au plus)"
_CELSIUS = ("degree-celsius", "degrés Celsius", "°C")
_MILLIMETRES = ("millimetre", "millimètres", "mm")
_METRES = ("metre", "mètres", "m")
_WIND = ("metre-per-second", "mètres par seconde", "m/s")
_PERCENT = ("percent", "pour cent", "%")
_DAYS = ("day", "jours", "jours")
#: Their limits are typed, not computed: the cities of three countries would decide for the world.
_Measure = partial(Statistic, theme=CLIMATE, decimals=1)


class ClimatePipeline(StatisticPipeline):
    followed_by = ("missing-data",)
    needs = ("natural-earth",)
    # A place without an outline has no figure: it gets one at the next refresh.
    after = (
        "reference-borders", "ign-france-divisions", "bkg-germany-divisions",
        "census-united-states-divisions", "ign-france-communes", "bkg-germany-gemeinden",
        "census-united-states-places",
    )  # fmt: skip
    # The portal adds the year that has ended in summer.
    refresh_every: timedelta | None = timedelta(days=90)
    keep_files = 1
    max_duration = timedelta(hours=2)
    authority = Authority.INTERNATIONAL
    levels: tuple[str, ...] = (LEVEL, DIVISION, CITY)
    page = "https://climateknowledgeportal.worldbank.org/"
    status: str

    def get_granularity(self):
        return get_levels()

    def to_facts(self, key, label, layers, values, population):
        """One figure for each layer. Nothing is said where the source has none."""
        for layer, value in zip(layers, values, strict=True):
            if value is np.ma.masked:
                continue
            yield Fact(
                f"{key}/{layer.first}-{layer.last}",
                ObservationFact(
                    indicator=self.indicator,
                    subject_kind=KIND,
                    subject_key=key,
                    label=label,
                    unit=self.unit,
                    population=population,
                    valid=TemporalRange(date(layer.first, 1, 1), date(layer.last + 1, 1, 1)),
                    # The files have more digits, which mean nothing. "+ 0" avoids "-0.00".
                    value=Decimal(f"{value:.2f}") + 0,
                    status=self.status,
                ),
            )


class ObservedClimate(ClimatePipeline):
    """Each year since 1950 for the countries and their divisions, and the normal of the cities.

    A year is given to the territories that existed on 1 July. The cities only have an average of
    thirty years: their cell is larger than them, and a figure a year would be six million more for
    each measure.
    """

    # Computed by a model from the measures of the time.
    status = ObservationStatus.ESTIMATED

    def facts(self, records, dataset):
        layers = list(records)
        in_normal = [NORMAL[0] <= layer.first <= NORMAL[1] for layer in layers]
        if sum(in_normal) != NORMAL[1] - NORMAL[0] + 1:
            raise ValueError(f"Some years are missing between {NORMAL[0]} and {NORMAL[1]}")
        values = stack(layers)
        days = [date(layer.first, 7, 1) for layer in layers]
        since = date(layers[0].first, 1, 1)
        for key, label, periods, shape in get_outlines((LEVEL, DIVISION), since):
            existed = [any(start <= day < end for start, end in periods) for day in days]
            known = np.ma.masked_array(_read(values, shape))
            known[~np.array(existed)] = np.ma.masked
            yield from self.to_facts(key, label, layers, known, f"Moyenne {_CELLS}")

        normal = [Layer(*NORMAL, None)]
        averages = values[in_normal].mean(axis=0, keepdims=True)
        during = f"Moyenne de {NORMAL[0]} à {NORMAL[1]}"
        for key, label, _, shape in get_outlines((CITY,), date(NORMAL[0], 1, 1)):
            yield from self.to_facts(
                key, label, normal, _read(averages, shape), f"{during} {_CELLS}"
            )


class ProjectedClimate(ClimatePipeline):
    """What the models project for the countries and the divisions."""

    status = ObservationStatus.FORECAST
    refresh_every = timedelta(days=180)
    levels = (LEVEL, DIVISION)

    def facts(self, records, dataset):
        layers = list(records)
        values = stack(layers)
        for key, label, _, shape in get_outlines(self.levels, date(layers[0].first, 1, 1)):
            yield from self.to_facts(
                key, label, layers, _read(values, shape),
                "Écart avec la moyenne 1995-2014, médiane des modèles CMIP6, scénario SSP2-4.5, "
                f"{_CELLS}",
            )  # fmt: skip


class SeaLevel(ClimatePipeline):
    code = "sea-level-projections"
    name = "Projections du niveau de la mer (GIEC, NASA)"
    provider = SeaLevelProvider()
    statistic = _Measure(
        "projected-sea-level",
        "Projection : montée de la mer",
        "Montée moyenne de la mer le long des côtes du territoire, par rapport à la moyenne "
        "1995-2014, si les émissions suivent le scénario intermédiaire SSP2-4.5. Le mouvement du "
        "sol est compris. C'est une projection, pas une prévision, et pas une carte des zones "
        "inondées : elle ne dit rien des marées, des tempêtes ni des digues.",
        _METRES,
        "0.1 0.2 0.3 0.5 0.7 1",
        60,
        decimals=2,
        color=_BLUE,
    )
    status = ObservationStatus.FORECAST
    refresh_every = None  # The edition is chosen in the provider.

    def facts(self, records, dataset):
        records = iter(records)
        ocean = Ocean(next(records))
        layers = list(records)
        values = stack(layers)
        for key, label, _, shape in get_outlines(self.levels, date(layers[0].first, 1, 1)):
            cells, weights = ONE_DEGREE.weigh(ocean.along(shape))
            if not len(cells):
                continue  # Inland.
            found = mean(values[:, cells], weights)
            if np.ma.is_masked(found):
                yield Rejection(
                    f"{key}/sea",
                    f"{label} is by the sea, but the source gives nothing for most of its coast: "
                    "the ground may rise faster than the sea.",
                )
            yield from self.to_facts(
                key, label, layers, found,
                "Mer à moins de 10 km environ des côtes, médiane des projections du GIEC, "
                "scénario SSP2-4.5 (grille de 1°)",
            )  # fmt: skip


def stack(layers):
    """The figures by layer, then by cell."""
    return np.ma.stack([layer.values.ravel() for layer in layers])


def _read(values, shape):
    """The mean of each layer over ``shape``."""
    cells, weights = QUARTER_DEGREE.weigh(QUARTER_DEGREE.cut(shape))
    return mean(values[:, cells], weights)


# Measured: ERA5


class Temperature(ObservedClimate):
    code = "era5-temperature"
    name = "Température moyenne (ERA5)"
    provider = ObservedClimateProvider("tas")
    statistic = _Measure(
        "temperature",
        "Température moyenne",
        "Température de l'air à 2 mètres du sol, moyenne de l'année, jour et nuit.",
        _CELSIUS,
        "-5 0 5 10 15 20 25",
        20,
        color=_RED,
        low_color=_PURPLE,
    )


class Precipitation(ObservedClimate):
    code = "era5-precipitation"
    name = "Précipitations (ERA5)"
    provider = ObservedClimateProvider("pr")
    statistic = _Measure(
        "precipitation",
        "Pluie et neige",
        "Hauteur d'eau tombée dans l'année, pluie et neige fondue.",
        _MILLIMETRES,
        "100 250 500 800 1200 2000 3000",
        21,
        decimals=0,
        color=_BLUE,
    )


class Humidity(ObservedClimate):
    code = "era5-humidity"
    name = "Humidité relative (ERA5)"
    provider = ObservedClimateProvider("hurs")
    statistic = _Measure(
        "relative-humidity",
        "Humidité de l'air",
        "Humidité relative de l'air près du sol, moyenne de l'année.",
        _PERCENT,
        "30 40 50 60 70 80",
        22,
        decimals=0,
        color=_BLUE,
    )


class Wind(ObservedClimate):
    code = "era5-wind"
    name = "Vent moyen (ERA5)"
    provider = ObservedClimateProvider("sfcwind")
    statistic = _Measure(
        "wind-speed",
        "Vent moyen",
        "Vitesse du vent près du sol, moyenne de l'année. Les rafales n'y sont pas.",
        _WIND,
        "1 2 3 4 5 6",
        23,
    )


class HotDays(ObservedClimate):
    code = "era5-hot-days"
    name = "Jours très chauds (ERA5)"
    provider = ObservedClimateProvider("hd35")
    statistic = _Measure(
        "hot-days",
        "Jours à 35 °C ou plus",
        "Nombre de jours de l'année où la température atteint 35 °C.",
        _DAYS,
        "1 5 15 30 60 120",
        24,
        color=_RED,
    )


class FrostDays(ObservedClimate):
    code = "era5-frost-days"
    name = "Jours de gel (ERA5)"
    provider = ObservedClimateProvider("fd")
    statistic = _Measure(
        "frost-days",
        "Jours de gel",
        "Nombre de jours de l'année où la température descend sous 0 °C.",
        _DAYS,
        "1 15 45 90 150 250",
        25,
        color=_BLUE,
    )


class HeavyRain(ObservedClimate):
    code = "era5-heavy-rain"
    name = "Pluies extrêmes (ERA5)"
    provider = ObservedClimateProvider("rx5day")
    statistic = _Measure(
        "heaviest-rain",
        "Plus forte pluie en 5 jours",
        "Eau tombée pendant les 5 jours les plus pluvieux de l'année. Des pluies fortes peuvent "
        "causer des crues, mais ce chiffre ne compte pas les inondations.",
        _MILLIMETRES,
        "25 50 75 100 150 250",
        26,
        decimals=0,
        color=_BLUE,
    )


class DrySpell(ObservedClimate):
    code = "era5-dry-spell"
    name = "Sécheresse (ERA5)"
    provider = ObservedClimateProvider("cdd")
    statistic = _Measure(
        "longest-dry-spell",
        "Plus longue période sans pluie",
        "Nombre de jours de suite avec moins de 1 mm d'eau, au plus long de l'année.",
        _DAYS,
        "15 30 45 60 90 150",
        27,
        decimals=0,
        color=_BROWN,
    )


# Projected: CMIP6

_PROJECTED = (
    "si les émissions suivent le scénario intermédiaire SSP2-4.5, par rapport à la moyenne "
    "1995-2014. C'est une projection sur vingt ans, pas une prévision."
)


class ProjectedWarming(ProjectedClimate):
    code = "cmip6-warming"
    name = "Projections de la température (CMIP6)"
    provider = ProjectedClimateProvider("tas")
    statistic = _Measure(
        "projected-warming",
        "Projection : réchauffement",
        f"Hausse de la température moyenne, {_PROJECTED}",
        _CELSIUS,
        "0.5 1 1.5 2 3 4",
        61,
        color=_RED,
    )


class ProjectedHotDays(ProjectedClimate):
    code = "cmip6-hot-days"
    name = "Projections des jours très chauds (CMIP6)"
    provider = ProjectedClimateProvider("hd35")
    statistic = _Measure(
        "projected-hot-days",
        "Projection : jours à 35 °C en plus",
        f"Jours de plus dans l'année où il fait 35 °C ou plus, {_PROJECTED}",
        _DAYS,
        "1 5 10 20 40 80",
        62,
        color=_RED,
    )


class ProjectedPrecipitation(ProjectedClimate):
    code = "cmip6-precipitation"
    name = "Projections des précipitations (CMIP6)"
    provider = ProjectedClimateProvider("prpercnt")
    statistic = _Measure(
        "projected-precipitation",
        "Projection : pluie et neige",
        f"Changement de la hauteur d'eau tombée dans l'année, {_PROJECTED}",
        _PERCENT,
        "-10 -5 0 5 10 20",
        63,
        color=_GREEN,
        low_color=_BROWN,
    )


class ProjectedHeavyRain(ProjectedClimate):
    code = "cmip6-heavy-rain"
    name = "Projections des pluies extrêmes (CMIP6)"
    provider = ProjectedClimateProvider("rx5day")
    statistic = _Measure(
        "projected-heaviest-rain",
        "Projection : fortes pluies",
        f"Eau en plus pendant les 5 jours les plus pluvieux de l'année, {_PROJECTED}",
        _MILLIMETRES,
        "-5 0 5 10 20 40",
        64,
        color=_GREEN,
        low_color=_BROWN,
    )
