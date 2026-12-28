"""What happened, when and where. Only epidemics for now.

To add wars, treaties or disasters, write a provider that yields ``Fact`` with an ``EventFact``,
then an ``EventPipeline`` with its category. The model, the API and the application do not change.
"""

from datetime import timedelta

from django_data_bridge import Pipeline
from django_events.loading import EventLoader, PlaceLoader
from django_events.models import Category, Place, Source

from worldincontext.providers.epidemics import EPIDEMIC, WIKIDATA, EpidemicsProvider
from worldincontext.providers.wikidata_places import WikidataPlacesProvider


class EventPipeline(Pipeline):
    """Events of one source. The provider yields them ready to record."""

    #: Code, name and description of the category of the events.
    category: tuple[str, str, str]
    #: What a reader must know to understand this source.
    note = ""
    followed_by = ("event-places",)

    def get_sink(self):
        return EventLoader(self.code)

    def prepare(self):
        code, name, description = self.category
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
    category = (
        EPIDEMIC,
        "Épidémie",
        "Beaucoup de cas d'une maladie au même endroit et au même moment.",
    )
    note = (
        "Les épidémies que des livres d'histoire ont retenues, surtout en Europe, en Chine et "
        "dans les Amériques : une zone vide ne veut pas dire qu'il n'y en a pas eu. Seules les "
        "années sont connues. Les nombres de morts sont des estimations, et comptent toute "
        "l'épidémie. Le sida, le paludisme et la Covid-19 n'y sont pas."
    )


class EventPlaces(Pipeline):
    """Names and points of the places that the events refer to."""

    code = "event-places"
    name = "Lieux des événements (Wikidata)"
    provider = WikidataPlacesProvider()
    needs = ("marani-epidemics",)
    refresh_every = timedelta(days=90)
    keep_files = 1

    def fetch(self, dataset, path):
        items = Place.objects.filter(scheme=WIKIDATA).values_list("code", flat=True)
        return self.provider.fetch(dataset, path, items=items)

    def get_sink(self):
        return PlaceLoader()
