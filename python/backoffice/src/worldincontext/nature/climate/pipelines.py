"""The climate of each territory: measured, then projected.

The sources give grids that cover the world. The figure of a territory is the mean of the cells
that it covers, so every territory with an outline has one, whatever its country. To add a measure
of the same portal, add a class of a few lines. The README says what the figures mean.
"""

from datetime import date, timedelta
from decimal import Decimal

import numpy as np
from data_bridge import Fact, Rejection
from django_data_coverage.models import Authority
from django_indicators.loading import ObservationFact
from django_indicators.models import IndicatorDefinition, IndicatorDisplay, ObservationStatus, Unit
from django_temporal_core import TemporalRange

from worldincontext.nature.climate.grid import ONE_DEGREE, QUARTER_DEGREE, mean
from worldincontext.nature.climate.places import get_levels, get_outlines
from worldincontext.nature.climate.sea import Ocean
from worldincontext.providers.climate_portal import (
    Layer,
    ObservedClimateProvider,
    ProjectedClimateProvider,
    SeaLevelProvider,
)
from worldincontext.society.population.pipelines import (
    CITY,
    DIVISION,
    KIND,
    LEVEL,
    PopulationPipeline,
)
from worldincontext.themes import CLIMATE

#: The years averaged for a city: the present reference of the World Meteorological Organization.
NORMAL = (1991, 2020)
_BLUE, _RED, _BROWN = "#1F6FB5", "#C0392B", "#8A5A1C"
#: On both sides of zero, the palest blue would be that of the sea.
_PURPLE, _GREEN = "#6C3FA0", "#1E7B4F"
_CELLS = "sur les dernières limites du territoire (mailles de 0,25°, 28 km au plus)"
_UNITS = {
    "degree-celsius": ("degrés Celsius", "°C"),
    "millimetre": ("millimètres", "mm"),
    "metre": ("mètres", "m"),
    "metre-per-second": ("mètres par seconde", "m/s"),
    "percent": ("pour cent", "%"),
    "day": ("jours", "jours"),
}


class ClimatePipeline(PopulationPipeline):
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
    revision = 1
    keep_files = 1
    max_duration = timedelta(hours=2)
    authority = Authority.INTERNATIONAL
    levels: tuple[str, ...] = (LEVEL, DIVISION, CITY)
    page = "https://climateknowledgeportal.worldbank.org/"
    status: str
    #: For the readers. An administrator can change all that follows: see ``IndicatorDisplay``.
    title: str
    definition: str
    #: Place in the list of the indicators.
    order: int
    decimals = 1
    #: Typed, not computed: the cities of three countries would decide for the world.
    limits: str
    color = low_color = ""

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

    def prepare(self):
        self.record_source()
        name, symbol = _UNITS[self.unit]
        unit, _ = Unit.objects.get_or_create(
            code=self.unit, defaults={"name": name, "symbol": symbol}
        )
        indicator, _ = IndicatorDefinition.objects.get_or_create(
            code=self.indicator, defaults={"name": self.title, "definition": self.definition}
        )
        IndicatorDisplay.objects.get_or_create(
            indicator=indicator,
            defaults={
                "unit": unit,
                "is_published": True,
                "position": self.order,
                "theme": CLIMATE,
                "decimals": self.decimals,
                "scale": "manual",
                "limits": self.limits,
                "color": self.color,
                "low_color": self.low_color,
            },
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
    indicator, unit, order, decimals = "projected-sea-level", "metre", 60, 2
    status = ObservationStatus.FORECAST
    refresh_every = None  # The edition is chosen in the provider.
    title = "Projection : montée de la mer"
    definition = (
        "Montée moyenne de la mer le long des côtes du territoire, par rapport à la moyenne "
        "1995-2014, si les émissions suivent le scénario intermédiaire SSP2-4.5. Le mouvement du "
        "sol est compris. C'est une projection, pas une prévision, et pas une carte des zones "
        "inondées : elle ne dit rien des marées, des tempêtes ni des digues."
    )
    limits = "0.1 0.2 0.3 0.5 0.7 1"
    color = _BLUE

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
    indicator, unit, order = "temperature", "degree-celsius", 20
    title = "Température moyenne"
    definition = "Température de l'air à 2 mètres du sol, moyenne de l'année, jour et nuit."
    limits = "-5 0 5 10 15 20 25"
    color, low_color = _RED, _PURPLE


class Precipitation(ObservedClimate):
    code = "era5-precipitation"
    name = "Précipitations (ERA5)"
    provider = ObservedClimateProvider("pr")
    indicator, unit, order, decimals = "precipitation", "millimetre", 21, 0
    title = "Pluie et neige"
    definition = "Hauteur d'eau tombée dans l'année, pluie et neige fondue."
    limits = "100 250 500 800 1200 2000 3000"
    color = _BLUE


class Humidity(ObservedClimate):
    code = "era5-humidity"
    name = "Humidité relative (ERA5)"
    provider = ObservedClimateProvider("hurs")
    indicator, unit, order, decimals = "relative-humidity", "percent", 22, 0
    title = "Humidité de l'air"
    definition = "Humidité relative de l'air près du sol, moyenne de l'année."
    limits = "30 40 50 60 70 80"
    color = _BLUE


class Wind(ObservedClimate):
    code = "era5-wind"
    name = "Vent moyen (ERA5)"
    provider = ObservedClimateProvider("sfcwind")
    indicator, unit, order = "wind-speed", "metre-per-second", 23
    title = "Vent moyen"
    definition = "Vitesse du vent près du sol, moyenne de l'année. Les rafales n'y sont pas."
    limits = "1 2 3 4 5 6"


class HotDays(ObservedClimate):
    code = "era5-hot-days"
    name = "Jours très chauds (ERA5)"
    provider = ObservedClimateProvider("hd35")
    indicator, unit, order = "hot-days", "day", 24
    title = "Jours à 35 °C ou plus"
    definition = "Nombre de jours de l'année où la température atteint 35 °C."
    limits = "1 5 15 30 60 120"
    color = _RED


class FrostDays(ObservedClimate):
    code = "era5-frost-days"
    name = "Jours de gel (ERA5)"
    provider = ObservedClimateProvider("fd")
    indicator, unit, order = "frost-days", "day", 25
    title = "Jours de gel"
    definition = "Nombre de jours de l'année où la température descend sous 0 °C."
    limits = "1 15 45 90 150 250"
    color = _BLUE


class HeavyRain(ObservedClimate):
    code = "era5-heavy-rain"
    name = "Pluies extrêmes (ERA5)"
    provider = ObservedClimateProvider("rx5day")
    indicator, unit, order, decimals = "heaviest-rain", "millimetre", 26, 0
    title = "Plus forte pluie en 5 jours"
    definition = (
        "Eau tombée pendant les 5 jours les plus pluvieux de l'année. Des pluies fortes peuvent "
        "causer des crues, mais ce chiffre ne compte pas les inondations."
    )
    limits = "25 50 75 100 150 250"
    color = _BLUE


class DrySpell(ObservedClimate):
    code = "era5-dry-spell"
    name = "Sécheresse (ERA5)"
    provider = ObservedClimateProvider("cdd")
    indicator, unit, order, decimals = "longest-dry-spell", "day", 27, 0
    title = "Plus longue période sans pluie"
    definition = "Nombre de jours de suite avec moins de 1 mm d'eau, au plus long de l'année."
    limits = "15 30 45 60 90 150"
    color = _BROWN


# Projected: CMIP6

_PROJECTED = (
    "si les émissions suivent le scénario intermédiaire SSP2-4.5, par rapport à la moyenne "
    "1995-2014. C'est une projection sur vingt ans, pas une prévision."
)


class ProjectedWarming(ProjectedClimate):
    code = "cmip6-warming"
    name = "Projections de la température (CMIP6)"
    provider = ProjectedClimateProvider("tas")
    indicator, unit, order = "projected-warming", "degree-celsius", 61
    title = "Projection : réchauffement"
    definition = f"Hausse de la température moyenne, {_PROJECTED}"
    limits = "0.5 1 1.5 2 3 4"
    color = _RED


class ProjectedHotDays(ProjectedClimate):
    code = "cmip6-hot-days"
    name = "Projections des jours très chauds (CMIP6)"
    provider = ProjectedClimateProvider("hd35")
    indicator, unit, order = "projected-hot-days", "day", 62
    title = "Projection : jours à 35 °C en plus"
    definition = f"Jours de plus dans l'année où il fait 35 °C ou plus, {_PROJECTED}"
    limits = "1 5 10 20 40 80"
    color = _RED


class ProjectedPrecipitation(ProjectedClimate):
    code = "cmip6-precipitation"
    name = "Projections des précipitations (CMIP6)"
    provider = ProjectedClimateProvider("prpercnt")
    indicator, unit, order = "projected-precipitation", "percent", 63
    title = "Projection : pluie et neige"
    definition = f"Changement de la hauteur d'eau tombée dans l'année, {_PROJECTED}"
    limits = "-10 -5 0 5 10 20"
    color, low_color = _GREEN, _BROWN


class ProjectedHeavyRain(ProjectedClimate):
    code = "cmip6-heavy-rain"
    name = "Projections des pluies extrêmes (CMIP6)"
    provider = ProjectedClimateProvider("rx5day")
    indicator, unit, order = "projected-heaviest-rain", "millimetre", 64
    title = "Projection : fortes pluies"
    definition = f"Eau en plus pendant les 5 jours les plus pluvieux de l'année, {_PROJECTED}"
    limits = "-5 0 5 10 20 40"
    color, low_color = _GREEN, _BROWN
