"""The sources of infrastructures. None of them depends on the borders.

To add one, write a provider that yields ``Fact`` with an ``InfrastructureFact``, then an
``InfrastructurePipeline``. A new kind goes in ``kinds.py``. The model, the API and the
application do not change.
"""

from datetime import timedelta

from django_data_bridge import Pipeline
from django_infrastructures.loading import InfrastructureLoader
from django_infrastructures.models import Category, Kind

from worldincontext.networks.infrastructures.kinds import (
    AIRPORTS,
    CABLES,
    KINDS,
    MONUMENTS,
    MUSEUMS,
    PARKS,
    PORTS,
    POWER_PLANTS,
    RAILWAYS,
    ROADS,
    STATIONS,
)
from worldincontext.providers.emodnet_cables import EmodnetCablesProvider
from worldincontext.providers.french_monuments import NationalMonumentsProvider
from worldincontext.providers.french_museums import FrenchMuseumsProvider
from worldincontext.providers.national_park_service import NationalParksProvider
from worldincontext.providers.natural_earth_transport import (
    NaturalEarthPortsProvider,
    NaturalEarthRailwaysProvider,
    NaturalEarthRoadsProvider,
)
from worldincontext.providers.ourairports import OurAirportsProvider
from worldincontext.providers.sncf import SncfStationsProvider
from worldincontext.providers.wikidata_monuments import WikidataMonumentsProvider
from worldincontext.providers.wri_power_plants import WriPowerPlantsProvider
from worldincontext.sources import declare_source

_DRAWN = (
    "Un fond de carte mondial dont la dernière édition est de mai 2022. Il ne donne aucune date "
    "d'ouverture : rien n'est montré avant cette édition. "
)


class InfrastructurePipeline(Pipeline):
    """Infrastructures of one kind, from one source. The provider yields them ready to record."""

    #: Code of one of ``KINDS``.
    kind: str
    #: What a reader must know to understand this source.
    note = ""

    def get_sink(self):
        return InfrastructureLoader(self.code)

    def prepare(self):
        # Never overwritten: an administrator can change these words.
        words = KINDS[self.kind]
        kind, _ = Kind.objects.get_or_create(
            code=words.code,
            defaults={
                "name": words.name,
                "description": words.description,
                "is_line": words.is_line,
                "unit": words.unit,
                "position": words.position,
            },
        )
        for position, (code, name) in enumerate(words.categories.items()):
            Category.objects.get_or_create(
                kind=kind, code=code, defaults={"name": name, "position": position}
            )
        declare_source(self)


class Roads(InfrastructurePipeline):
    code = "natural-earth-roads"
    name = "Routes du monde (Natural Earth)"
    kind = ROADS
    provider = NaturalEarthRoadsProvider()
    note = _DRAWN + (
        "Les petites routes n'y sont pas, et le détail change d'un pays à l'autre : une zone vide "
        "ne veut pas dire qu'il n'y a pas de route."
    )


class Railways(InfrastructurePipeline):
    code = "natural-earth-railways"
    name = "Voies ferrées du monde (Natural Earth)"
    kind = RAILWAYS
    provider = NaturalEarthRailwaysProvider()
    note = _DRAWN + (
        "Des lignes récentes peuvent manquer, et des lignes fermées y être encore. La source ne "
        "distingue pas les lignes à grande vitesse."
    )


class Ports(InfrastructurePipeline):
    code = "natural-earth-ports"
    name = "Ports du monde (Natural Earth)"
    kind = PORTS
    provider = NaturalEarthPortsProvider()
    note = _DRAWN + "Un millier de ports, sans leur trafic ni leur taille."


class Airports(InfrastructurePipeline):
    code = "ourairports"
    name = "Aéroports du monde (OurAirports)"
    kind = AIRPORTS
    provider = OurAirportsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    note = (
        "Une liste tenue par des bénévoles, à jour. Elle ne donne aucune date d'ouverture : avant "
        "2025, seuls les aéroports dont Eurostat connaît le trafic sont montrés. Les petits "
        "aérodromes sans vol régulier et les aéroports fermés n'y sont pas."
    )


class Stations(InfrastructurePipeline):
    code = "sncf-stations"
    name = "Gares de France (SNCF)"
    kind = STATIONS
    provider = SncfStationsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    note = (
        "Les gares de voyageurs de la SNCF ouvertes aujourd'hui. La source ne donne aucune date "
        "d'ouverture : avant 2025, seules les gares dont la SNCF connaît la fréquentation sont "
        "montrées. Celles qui ont fermé, et celles des autres compagnies, n'y sont pas."
    )


class PowerPlants(InfrastructurePipeline):
    code = "wri-power-plants"
    name = "Centrales électriques du monde (World Resources Institute)"
    kind = POWER_PLANTS
    provider = WriPowerPlantsProvider()
    note = (
        "La source s'est arrêtée en 2021 : les centrales ouvertes ou fermées depuis n'y sont pas "
        "à jour. La moitié n'a pas d'année de mise en service : elles ne sont montrées qu'à partir "
        "du jour où la source les connaît. Pour une centrale agrandie, l'année est une moyenne. "
        "Les petites installations manquent dans beaucoup de pays."
    )


class Cables(InfrastructurePipeline):
    code = "emodnet-cables"
    name = "Câbles sous-marins des mers d'Europe (EMODnet)"
    kind = CABLES
    provider = EmodnetCablesProvider()
    note = (
        "Les tracés publiés par la France, l'Allemagne, l'Espagne et Malte, y compris autour de "
        "l'outre-mer français. Le reste du monde manque : une mer vide ne veut pas dire qu'elle "
        "n'a pas de câble. L'état est celui de décembre 2026, quelle que soit la date choisie, et "
        "deux pays se contredisent parfois sur un même câble. Seuls les câbles d'Orange ont une "
        "année de pose ; les autres ne sont montrés que depuis 2025."
    )


class FrenchMuseums(InfrastructurePipeline):
    code = "french-museums"
    name = "Musées de France (ministère de la Culture)"
    kind = MUSEUMS
    provider = FrenchMuseumsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    note = (
        "Les musées qui ont l'appellation « musée de France » : des musées privés très visités "
        "n'y sont pas, ni les monuments et les châteaux qui ne sont pas des musées. La source ne "
        "donne pas de date d'ouverture : avant 2025, seuls les musées dont elle connaît la "
        "fréquentation sont montrés."
    )


class NationalMonuments(InfrastructurePipeline):
    code = "french-national-monuments"
    name = "Monuments nationaux de France (ministère de la Culture)"
    kind = MONUMENTS
    provider = NationalMonumentsProvider()
    note = (
        "Les monuments que gère le Centre des monuments nationaux. Leur position vient de "
        "Wikidata. Pour une cathédrale, seules les visites payantes des tours, du trésor ou du "
        "cloître sont comptées. Avant 2025, seuls les monuments déjà comptés sont montrés."
    )


class OtherMonuments(InfrastructurePipeline):
    code = "wikidata-monuments"
    name = "Autres monuments de France (Wikidata)"
    kind = MONUMENTS
    provider = WikidataMonumentsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    note = (
        "Les monuments décrits par le ministère de la Culture (base Mérimée) dont des bénévoles "
        "ont noté la fréquentation : tour Eiffel, palais des papes, phares, châteaux du pays "
        "cathare… Ceux du Centre des monuments nationaux et les « musées de France » viennent "
        "d'une autre source. Beaucoup de châteaux connus manquent : personne n'a noté leurs "
        "visites."
    )


class NationalParks(InfrastructurePipeline):
    code = "nps-parks"
    name = "Parcs nationaux des États-Unis (National Park Service)"
    kind = PARKS
    provider = NationalParksProvider()
    note = (
        "Les sites dont le National Park Service compte les visiteurs. Leur nom vient de Wikidata. "
        "Un parc est un point, même s'il est très étendu ou fait de plusieurs morceaux. Avant "
        "2025, seuls les sites déjà comptés sont montrés."
    )
