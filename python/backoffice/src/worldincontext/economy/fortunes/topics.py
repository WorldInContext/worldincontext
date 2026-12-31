"""One topic: the known fortunes of a country. Their sources are those of links."""

from worldincontext.links.records import FORTUNE
from worldincontext.links.topics import rows_of
from worldincontext.progress.collect import TopicInfo
from worldincontext.themes import ECONOMY

FORTUNES = "fortunes"


def collect(world):
    # Most countries have nobody in these lists: nothing is missing there.
    yield TopicInfo(
        code=FORTUNES, name="Plus grosses fortunes", sector=ECONOMY, position=945, is_expected=False
    )
    yield from world.entries(rows_of({FORTUNE: FORTUNES}))
