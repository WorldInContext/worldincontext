"""The part of each territory that a rare flood would cover.

As for the climate, the source only gives a grid. It asks not to use it for a precise place, so the
cities have no figure.
"""

from datetime import date, timedelta
from functools import partial

from django_indicators.models import ObservationStatus

from worldincontext.figures.statistics import Statistic
from worldincontext.nature.climate.grid import TWENTIETH_DEGREE, mean
from worldincontext.nature.climate.pipelines import ClimatePipeline, stack
from worldincontext.nature.climate.places import get_outlines
from worldincontext.providers.aqueduct import AqueductFloodsProvider
from worldincontext.territories import DIVISION, LEVEL
from worldincontext.themes import CLIMATE

#: Square kilometres. Below, the model of the rivers gives the same depth to a whole island: it saw
#: 68 % of Antigua under water. The source does not vouch for small places either.
SMALLEST = 500
_SQUARE_DEGREE = 111.32**2
_COAST = "inuncoast_rcp4p5_wtsub_{}_rp0100_0_perc_50"
_CAUTION = (
    "Les digues ne sont pas comptées : un pays bien protégé, comme les Pays-Bas, a un chiffre "
    "élevé. Seule l'eau d'au moins 10 cm compte."
)
_PERCENT = ("percent", "pour cent", "%")
_LIMITS = "0.5 1 2 5 10 20"
_Measure = partial(Statistic, theme=CLIMATE, decimals=1, color="#1F6FB5")


class Floods(ClimatePipeline):
    # The maps are those of one edition.
    refresh_every = None
    levels = (LEVEL, DIVISION)
    # One reference for all times: the other years are not gaps to fill.
    is_expected_everywhere = False
    page = "https://www.wri.org/aqueduct"
    status = ObservationStatus.ESTIMATED
    #: How the figures were computed.
    population: str

    def facts(self, records, dataset):
        layers = list(records)
        values = stack(layers)
        # The territories of today, even for the reference of 1980.
        for key, label, _, shape in get_outlines(self.levels, date.today() - timedelta(days=1)):
            cells, weights = TWENTIETH_DEGREE.weigh(TWENTIETH_DEGREE.cut(shape))
            if weights.sum() * _SQUARE_DEGREE < SMALLEST:
                continue
            known = mean(values[:, cells], weights)
            yield from self.to_facts(key, label, layers, known, self.population)


class RiverFloods(Floods):
    code = "aqueduct-river-floods"
    name = "Crues des rivières (Aqueduct)"
    # The name of the file has this year.
    provider = AqueductFloodsProvider(
        "river", {1980: "inunriver_historical_000000000WATCH_1980_rp00100"}
    )
    statistic = _Measure(
        "river-flood-area",
        "Zones exposées aux crues",
        "Part du territoire que couvrirait une crue si forte qu'elle a, chaque année, une chance "
        f"sur cent d'arriver, d'après un modèle. {_CAUTION} Les petits cours d'eau et les "
        "ruissellements en ville n'y sont pas.",
        _PERCENT,
        _LIMITS,
        28,
    )
    population = "Crue centennale des rivières, sans digues, climat de référence (1980)"


class CoastalFloods(Floods):
    code = "aqueduct-coastal-floods"
    name = "Inondations par la mer (Aqueduct)"
    # The source does not date its reference: it is kept with that of the rivers.
    provider = AqueductFloodsProvider("coast", {1980: "inuncoast_historical_wtsub_hist_rp0100_0"})
    statistic = _Measure(
        "coastal-flood-area",
        "Zones exposées à la mer",
        "Part du territoire que couvrirait la mer lors d'une tempête si forte qu'elle a, chaque "
        f"année, une chance sur cent d'arriver, d'après un modèle. {_CAUTION}",
        _PERCENT,
        _LIMITS,
        29,
    )
    population = "Submersion centennale, sans digues, climat de référence (non daté par la source)"


class ProjectedCoastalFloods(Floods):
    code = "aqueduct-coastal-floods-projections"
    name = "Projections des inondations par la mer (Aqueduct)"
    provider = AqueductFloodsProvider(
        "coast_rcp45", {year: _COAST.format(year) for year in (2030, 2050, 2080)}
    )
    statistic = _Measure(
        "projected-coastal-flood-area",
        "Projection : zones exposées à la mer",
        "Part du territoire que couvrirait la mer lors d'une tempête si forte qu'elle a, chaque "
        "année, une chance sur cent d'arriver, si les émissions suivent le scénario intermédiaire "
        f"RCP 4.5. C'est une projection, pas une prévision. {_CAUTION}",
        _PERCENT,
        _LIMITS,
        65,
    )
    status = ObservationStatus.FORECAST
    population = (
        "Submersion centennale, sans digues, scénario RCP 4.5, montée médiane de la mer, "
        "enfoncement du sol compris"
    )
