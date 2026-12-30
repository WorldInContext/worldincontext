"""What happened, when and where: epidemics, wars, revolutions, treaties, and the news.

To add disasters, write a provider that yields ``Fact`` with an ``EventFact``,
then an ``EventPipeline`` with its categories. The model, the API and the application do not change.
"""

import zipfile
from datetime import timedelta
from decimal import Decimal
from math import cos, radians

from data_bridge import Fact
from django_data_bridge import Pipeline
from django_data_bridge.models import Snapshot
from django_events.loading import EventLoader, PlaceFact, PlaceLoader
from django_events.models import Category, Event, Place, Source

from worldincontext.providers.epidemics import EPIDEMIC, WIKIDATA, EpidemicsProvider
from worldincontext.providers.ucdp import CELLS, CONFLICT, FIGHTING, UcdpProvider, middle_of
from worldincontext.providers.wikidata_events import (
    FIGHT,
    REVOLUTION,
    TREATY,
    WAR,
    WikidataEventsProvider,
)
from worldincontext.providers.wikidata_places import WikidataPlacesProvider
from worldincontext.providers.wikipedia_news import NEWS, WikipediaNewsProvider


class EventPipeline(Pipeline):
    """Events of one source. The provider yields them ready to record."""

    #: Code, name and description of each category of events.
    categories: tuple[tuple[str, str, str], ...]
    #: What a reader must know to understand this source.
    note = ""
    followed_by = ("event-places",)

    def get_sink(self):
        return EventLoader(self.code)

    def prepare(self):
        for code, name, description in self.categories:
            # Never overwritten: an administrator can change these words.
            Category.objects.get_or_create(
                code=code, defaults={"name": name, "description": description}
            )
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.provider.site_url,
                "license": self.provider.license,
                "note": self.note,
            },
        )


class Epidemics(EventPipeline):
    code = "marani-epidemics"
    name = "Grandes épidémies de 1500 à 2018 (Marani et al.)"
    provider = EpidemicsProvider()  # A fixed edition: the next one is another address.
    categories = (
        (
            EPIDEMIC,
            "Épidémie",
            "Beaucoup de cas d'une maladie au même endroit et au même moment.",
        ),
    )
    note = (
        "Les épidémies que des livres d'histoire ont retenues, surtout en Europe, en Chine et "
        "dans les Amériques : une zone vide ne veut pas dire qu'il n'y en a pas eu. Seules les "
        "années sont connues. Les nombres de morts sont des estimations, et comptent toute "
        "l'épidémie. Le sida, le paludisme et la Covid-19 n'y sont pas."
    )


class GreatEvents(EventPipeline):
    code = "wikidata-events"
    name = "Guerres, révolutions, traités et batailles (Wikidata)"
    provider = WikidataEventsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    categories = (
        (WAR, "Guerre", "Un conflit armé, d'une guerre civile à une guerre mondiale."),
        (REVOLUTION, "Révolution", "Un changement brusque de régime, ou une tentative."),
        (TREATY, "Traité", "Un accord entre États, le jour de sa signature."),
        (FIGHT, "Bataille", "Une bataille ou un siège, là où ils ont eu lieu."),
    )
    note = (
        "Une encyclopédie écrite par des bénévoles, avec les oublis que cela suppose : l'Europe "
        "et l'Amérique du Nord y sont mieux décrites que le reste du monde. Les guerres, les "
        "révolutions et les traités sont ceux dont parlent le plus de Wikipédias. Les nombres de "
        "morts sont des estimations."
    )


class Conflicts(EventPipeline):
    code = "ucdp-conflicts"
    name = "Combats depuis 1989, mois par mois (UCDP)"
    provider = UcdpProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    followed_by = ("ucdp-cells",)
    categories = (
        (
            CONFLICT,
            "Conflit armé",
            "Un conflit entre un État et un groupe armé, entre États, ou entre groupes armés.",
        ),
        (
            FIGHTING,
            "Combats d'un mois",
            "Les combats d'un conflit pendant un mois. Ils servent aux zones de conflit.",
        ),
    )
    note = (
        "Des combats relevés dans la presse et les rapports, avec au moins un mort. Les violences "
        "contre des civils hors des combats n'y sont pas. Les morts sont la meilleure estimation "
        "de la source, souvent trop basse. L'année en cours est provisoire."
    )


class News(EventPipeline):
    code = "wikipedia-news"
    name = "Actualité depuis 2020, jour par jour (Wikipédia)"
    provider = WikipediaNewsProvider()
    refresh_every = timedelta(days=1)
    #: A run stops after its budget, and the next one goes on with the older months.
    max_duration = timedelta(hours=1)
    keep_files = 1
    #: Volunteers write a sentence again, and move it, more often than a register does.
    max_withdrawn_share = 0.3
    followed_by = ("news-places",)
    categories = ((NEWS, "Actualité", "Un fait marquant du jour, raconté par Wikipédia."),)
    note = (
        "Les faits marquants choisis et résumés par les bénévoles de Wikipédia, environ un par "
        "jour. La France et l'Europe y sont plus présentes que le reste du monde. Une phrase peut "
        "être corrigée ou retirée ensuite. Les lieux sont ceux que la phrase cite."
    )

    def fetch(self, dataset, path):
        former = Snapshot.objects.filter(provider=self.provider.name).exclude(file="").first()
        if former is None or not former.file.storage.exists(former.file.name):
            return self.provider.fetch(dataset, path)
        with former.file.open("rb") as file, zipfile.ZipFile(file) as archive:
            return self.provider.fetch(dataset, path, archive)


class ConflictCells(Pipeline):
    """The points of the squares where the fights are counted."""

    code = "ucdp-cells"
    name = "Cases des combats (calculées)"
    needs = ("ucdp-conflicts",)

    def facts(self, records, dataset):
        cells = Place.objects.filter(scheme=CELLS).order_by("code")
        for cell in cells.values_list("code", flat=True):
            latitude, longitude = middle_of(cell)
            # Half a degree is 55.66 km on a meridian, and less and less on a parallel.
            area = 55.66**2 * cos(radians(latitude))
            yield Fact(
                cell,
                PlaceFact(
                    scheme=CELLS,
                    code=cell,
                    name=f"Case {cell}",
                    latitude=Decimal(str(latitude)),
                    longitude=Decimal(str(longitude)),
                    area_km2=Decimal(f"{area:.2f}"),
                    citation="PRIO-GRID, https://grid.prio.org/",
                ),
            )

    def get_sink(self):
        return PlaceLoader()


class EventPlaces(Pipeline):
    """Names and points of the places that the events refer to."""

    code = "event-places"
    name = "Lieux des événements (Wikidata)"
    provider = WikidataPlacesProvider()
    after = ("marani-epidemics", "wikidata-events")
    refresh_every = timedelta(days=90)
    keep_files = 1

    def fetch(self, dataset, path):
        items = Place.objects.filter(scheme=WIKIDATA).values_list("code", flat=True)
        return self.provider.fetch(dataset, path, items=items)

    def get_sink(self):
        return PlaceLoader()


class NewsPlaces(EventPlaces):
    """The places of the news alone: there are new ones every day."""

    code = "news-places"
    name = "Lieux de l'actualité (Wikidata)"
    needs = ("wikipedia-news",)
    after = ()

    def fetch(self, dataset, path):
        places = Event.objects.current().filter(source__code=News.code).values_list("places")
        items = {place["code"] for (found,) in places for place in found}
        return self.provider.fetch(dataset, path, items=items)
