"""The map itself: the countries, their parts and their cities."""

from worldincontext.progress.collect import TopicInfo
from worldincontext.progress.models import Level
from worldincontext.progress.topics import covered, datasets_of
from worldincontext.themes import TERRITORY

from .coverage import DOMAIN

_TOPICS = {
    Level.COUNTRY: ("borders", "Frontières"),
    Level.DIVISION: ("divisions", "Régions et départements"),
    Level.CITY: ("cities", "Communes et villes"),
}


def collect(world):
    for position, (code, name) in enumerate(_TOPICS.values()):
        yield TopicInfo(code=code, name=name, sector=TERRITORY, position=10 + position)
    yield from datasets_of([DOMAIN])
    yield from world.entries(_rows(world))


def _rows(world):
    for _, source, key, first, last, items in covered([DOMAIN], str):
        place = world.find(key)
        # The parts of a country that are gone would be counted among those of today.
        if place and (place[1] == Level.COUNTRY or last is None):
            yield _TOPICS[place[1]][0], source, key, first, last, items
