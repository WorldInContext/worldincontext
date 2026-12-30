"""How many people and goods travel, and how punctual the trains are.

To add a source, write a provider that yields ``PopulationRecord``, then a pipeline here.
"""

from dataclasses import dataclass, replace

from data_bridge import Rejection
from django_data_coverage.models import Authority, Role
from django_indicators.models import (
    Dimension,
    DimensionValue,
    IndicatorDefinition,
    IndicatorDisplay,
    Scale,
    Unit,
)
from django_infrastructures.models import Infrastructure

from worldincontext.providers import eurostat_transport as eurostat
from worldincontext.providers import sncf
from worldincontext.society.population.pipelines import DivisionPopulation, PopulationPipeline
from worldincontext.themes import TRANSPORT


@dataclass(frozen=True)
class Traffic:
    """An indicator, and how the readers first see it. An administrator can change that."""

    code: str
    name: str
    definition: str
    #: Code, name and symbol.
    unit: tuple[str, str, str]
    limits: str
    position: int
    decimals: int = 0
    color: str = ""
    #: Not for what changes from one month to the next: see ``IndicatorDisplay``.
    keeps_last: bool = True
    #: Code, name and values of what the figures are split by, if they are.
    dimension: tuple[str, str, dict[str, str]] | None = None

    def show(self):
        """Create what is missing, and leave the rest as an administrator chose it."""
        code, name, symbol = self.unit
        unit, _ = Unit.objects.get_or_create(code=code, defaults={"name": name, "symbol": symbol})
        indicator, _ = IndicatorDefinition.objects.get_or_create(
            code=self.code, defaults={"name": self.name, "definition": self.definition}
        )
        IndicatorDisplay.objects.get_or_create(
            indicator=indicator,
            defaults={
                "unit": unit,
                "is_published": True,
                "theme": TRANSPORT,
                "position": self.position,
                "decimals": self.decimals,
                "scale": Scale.MANUAL,
                "limits": self.limits,
                "color": self.color,
                "keeps_last": self.keeps_last,
            },
        )
        if self.dimension:
            code, name, values = self.dimension
            dimension, _ = Dimension.objects.get_or_create(code=code, defaults={"name": name})
            indicator.dimensions.add(dimension)
            for code, name in values.items():
                DimensionValue.objects.get_or_create(
                    dimension=dimension, code=code, defaults={"name": name}
                )


_PASSENGERS = ("passenger", "passagers", "")
_TONNES = ("tonne", "tonnes", "t")
_PERCENT = ("percent", "pour cent", "%")
_PARTIAL = "Avant 2004, de petits aéroports manquent : le chiffre est une estimation."
AIRPORT_PASSENGERS = Traffic(
    "airport-passengers",
    "Passagers des aéroports",
    "Passagers arrivés et partis dans l'année, quelle que soit la compagnie. À l'intérieur d'un "
    f"même pays ou d'une même région, un voyage ne compte qu'une fois. {_PARTIAL}",
    _PASSENGERS,
    "100000 1000000 5000000 20000000 50000000 100000000 200000000",
    170,
)
AIRPORT_FREIGHT = Traffic(
    "airport-freight",
    "Fret aérien",
    f"Marchandises et courrier chargés et déchargés des avions dans l'année. {_PARTIAL}",
    _TONNES,
    "1000 10000 50000 200000 1000000 2000000",
    171,
)
PORT_PASSENGERS = Traffic(
    "port-passengers",
    "Passagers des ports",
    "Passagers embarqués et débarqués dans l'année, surtout des ferries. Dans le total d'un pays, "
    "une traversée entre deux de ses ports compte deux fois : une au départ, une à l'arrivée. Dans "
    "une région, elle ne compte qu'une fois.",
    _PASSENGERS,
    "100000 1000000 3000000 10000000 20000000 40000000",
    172,
)
PORT_FREIGHT = Traffic(
    "port-freight",
    "Marchandises des ports",
    "Poids des marchandises chargées et déchargées dans les ports de mer dans l'année. Dans le "
    "total d'un pays, ce qui va d'un de ses ports à l'autre compte deux fois.",
    _TONNES,
    "1000000 10000000 30000000 100000000 200000000 400000000",
    173,
)

STATION_PASSENGERS = Traffic(
    "station-passengers",
    "Voyageurs des gares",
    "Voyageurs montés et descendus dans les gares SNCF dans l'année, estimés par la SNCF. Un "
    "voyage compte dans la gare de départ et dans celle d'arrivée. Depuis 2025, la SNCF compte "
    "autrement : ne comparez pas avec les années d'avant.",
    ("traveller", "voyageurs", ""),
    "1000000 5000000 20000000 50000000 100000000 500000000",
    174,
)
TER_PUNCTUALITY = Traffic(
    "ter-punctuality",
    "Ponctualité des TER",
    "Part des trains régionaux arrivés à leur terminus avec moins de 5 minutes de retard dans le "
    "mois. Les trains supprimés ne comptent pas. La source n'a ni l'Île-de-France ni la Corse.",
    _PERCENT,
    "80 85 88 91 94 97",
    175,
    decimals=1,
    keeps_last=False,
)
TGV_PUNCTUALITY = Traffic(
    "tgv-punctuality",
    "Ponctualité des TGV",
    "Part des TGV à l'heure à leur arrivée dans le mois, vers chaque destination. Un train est en "
    "retard à partir de 5 minutes pour un trajet de moins d'une heure et demie, de 10 minutes "
    "jusqu'à trois heures, et de 15 minutes au-delà. Les trains supprimés ne comptent pas. Un même "
    "train dessert plusieurs villes : la source ne donne pas de total.",
    _PERCENT,
    "70 75 80 85 90 95",
    176,
    decimals=1,
    dimension=(sncf.TGV_DESTINATION, "Destination", sncf.TGV_DESTINATIONS),
)


class _Shown:
    """Gives an import the indicator and the unit of its traffic."""

    traffic: Traffic
    revision = 1
    followed_by = ()
    is_expected_everywhere = False

    @property
    def indicator(self):
        return self.traffic.code

    @property
    def unit(self):
        return self.traffic.unit[0]

    @property
    def page(self):
        return self.provider.site_url

    def prepare(self):
        self.traffic.show()
        super().prepare()


class CountryTraffic(_Shown, PopulationPipeline):
    """The traffic of whole countries."""


class RegionTraffic(_Shown, DivisionPopulation):
    """The traffic of the parts of a country."""


class PlaceTraffic(_Shown, PopulationPipeline):
    """The traffic of airports or stations: the infrastructures of another import.

    The key of a figure is the ``record_id`` of the infrastructure, the same in all its versions.
    """

    subject_kind = level = "infrastructure"
    after = ()
    #: Code of the source of the infrastructures, which has to be imported before.
    places: str

    @property
    def needs(self):
        return (self.places,)

    def get_places(self):
        """The ``record_id`` and the name of each infrastructure, by the code of the figures."""
        raise NotImplementedError

    def facts(self, records, dataset):
        places, unknown = self.get_places(), {}
        for record in records:
            if isinstance(record, Rejection):
                yield record
            elif record.country in places:
                key, label = places[record.country]
                yield self.to_fact(replace(record, label=label), key)
            else:
                unknown[record.country] = record.label
        for code, label in unknown.items():
            yield Rejection(f"place/{code}", f"{label} is not among the places of {self.places}.")


# Europe: Eurostat


class EuropeTraffic(CountryTraffic):
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION


class EuropeRegionTraffic(RegionTraffic):
    authority = Authority.INTERNATIONAL
    needs = ("ign-france-divisions", "bkg-germany-divisions")


class EuropeAirPassengers(EuropeTraffic):
    code = "eurostat-airport-passengers"
    name = "Passagers des aéroports des pays d'Europe (Eurostat)"
    traffic = AIRPORT_PASSENGERS
    provider = eurostat.AIR_PASSENGERS


class EuropeAirFreight(EuropeTraffic):
    code = "eurostat-airport-freight"
    name = "Fret aérien des pays d'Europe (Eurostat)"
    traffic = AIRPORT_FREIGHT
    provider = eurostat.AIR_FREIGHT


class EuropeSeaPassengers(EuropeTraffic):
    code = "eurostat-port-passengers"
    name = "Passagers des ports des pays d'Europe (Eurostat)"
    traffic = PORT_PASSENGERS
    provider = eurostat.SEA_PASSENGERS


class EuropeSeaFreight(EuropeTraffic):
    code = "eurostat-port-freight"
    name = "Marchandises des ports des pays d'Europe (Eurostat)"
    traffic = PORT_FREIGHT
    provider = eurostat.SEA_FREIGHT


class RegionAirPassengers(EuropeRegionTraffic):
    code = "eurostat-airport-passengers-regions"
    name = "Passagers des aéroports des régions de France et des Länder (Eurostat)"
    traffic = AIRPORT_PASSENGERS
    provider = eurostat.REGION_AIR_PASSENGERS


class RegionAirFreight(EuropeRegionTraffic):
    code = "eurostat-airport-freight-regions"
    name = "Fret aérien des régions de France et des Länder (Eurostat)"
    traffic = AIRPORT_FREIGHT
    provider = eurostat.REGION_AIR_FREIGHT


class RegionSeaPassengers(EuropeRegionTraffic):
    code = "eurostat-port-passengers-regions"
    name = "Passagers des ports des régions de France et des Länder (Eurostat)"
    traffic = PORT_PASSENGERS
    provider = eurostat.REGION_SEA_PASSENGERS


class RegionSeaFreight(EuropeRegionTraffic):
    code = "eurostat-port-freight-regions"
    name = "Marchandises des ports des régions de France et des Länder (Eurostat)"
    traffic = PORT_FREIGHT
    provider = eurostat.REGION_SEA_FREIGHT


class AirportTraffic(PlaceTraffic):
    authority = Authority.INTERNATIONAL
    places = "ourairports"

    def get_places(self):
        airports = Infrastructure.objects.current().filter(source__code=self.places)
        return {
            # The address of its page ends with its ICAO code, that no field has.
            evidence.rstrip("/").rpartition("/")[2]: (str(record), name[:200])
            for evidence, record, name in airports.values_list("evidence", "record_id", "name")
        }


class EachAirportPassengers(AirportTraffic):
    code = "eurostat-airport-passengers-each"
    name = "Passagers de chaque aéroport d'Europe (Eurostat)"
    traffic = AIRPORT_PASSENGERS
    provider = eurostat.AIRPORT_PASSENGERS


class EachAirportFreight(AirportTraffic):
    code = "eurostat-airport-freight-each"
    name = "Fret de chaque aéroport d'Europe (Eurostat)"
    traffic = AIRPORT_FREIGHT
    provider = eurostat.AIRPORT_FREIGHT


# France: SNCF


class StationTraffic(PlaceTraffic):
    authority = Authority.OFFICIAL
    places = "sncf-stations"

    def get_places(self):
        stations = Infrastructure.objects.current().filter(source__code=self.places)
        return {
            uic: (str(record), name[:200])
            for codes, record, name in stations.values_list("code", "record_id", "name")
            for uic in codes.split()
        }


class EachStationPassengers(StationTraffic):
    code = "sncf-station-passengers-each"
    name = "Voyageurs de chaque gare jusqu'en 2024 (SNCF)"
    traffic = STATION_PASSENGERS
    provider = sncf.TRAVELLERS_BY_STATION


class EachStationPassengersSince2025(StationTraffic):
    code = "sncf-station-passengers-each-2025"
    name = "Voyageurs de chaque gare depuis 2025 (SNCF)"
    traffic = STATION_PASSENGERS
    provider = sncf.TRAVELLERS_BY_STATION_SINCE_2025


class TgvPunctuality(StationTraffic):
    code = "sncf-tgv-punctuality"
    name = "Ponctualité des TGV au départ de chaque gare (SNCF)"
    traffic = TGV_PUNCTUALITY
    provider = sncf.SncfTgvProvider()


class FranceTraffic(RegionTraffic):
    needs = ("ign-france-divisions",)


class DivisionStationPassengers(FranceTraffic):
    code = "sncf-station-passengers"
    name = "Voyageurs des gares des régions et départements jusqu'en 2024 (SNCF)"
    traffic = STATION_PASSENGERS
    provider = sncf.TRAVELLERS_BY_DIVISION


class DivisionStationPassengersSince2025(FranceTraffic):
    code = "sncf-station-passengers-2025"
    name = "Voyageurs des gares des régions et départements depuis 2025 (SNCF)"
    traffic = STATION_PASSENGERS
    provider = sncf.TRAVELLERS_BY_DIVISION_SINCE_2025


class TerPunctuality(FranceTraffic):
    code = "sncf-ter-punctuality"
    name = "Ponctualité des TER par région (SNCF)"
    traffic = TER_PUNCTUALITY
    provider = sncf.SncfTerProvider()
