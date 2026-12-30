from worldincontext.progress.collect import TopicInfo
from worldincontext.progress.models import Level
from worldincontext.progress.topics import covered, datasets_of

from .publication import DOMAIN

SECTOR = "Vie politique"


def collect(world):
    yield TopicInfo(
        code="government", name="Dirigeants et gouvernement", sector=SECTOR, position=100
    )
    yield TopicInfo(
        code="local-leaders", name="Maires et dirigeants locaux", sector=SECTOR, position=101
    )
    yield from datasets_of([DOMAIN])
    yield from world.entries(_rows(world))


def _rows(world):
    for _, *row in covered([DOMAIN], str):
        if place := world.find(row[1]):
            yield "government" if place[1] == Level.COUNTRY else "local-leaders", *row
