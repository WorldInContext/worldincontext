"""One topic: the media of a country whose owners are known. Their sources are those of links."""

from worldincontext.culture.press.records import PUBLISHES
from worldincontext.links.topics import rows_of
from worldincontext.progress.collect import TopicInfo
from worldincontext.themes import MEDIA as SECTOR

#: Not ``media``: an administrator can have announced that one.
MEDIA = "media-owners"


def collect(world):
    yield TopicInfo(code=MEDIA, name="Médias et leurs propriétaires", sector=SECTOR, position=0)
    yield from world.entries(rows_of({PUBLISHES: MEDIA}))
