from django_data_coverage.models import Dataset
from django_geography_core.models import EmblemKind, TerritoryEmblem

from worldincontext.borders.topics import SECTOR
from worldincontext.progress.collect import TopicInfo
from worldincontext.progress.topics import datasets_of

from .publication import DOMAIN


def collect(world):
    yield TopicInfo(code="emblems", name="Drapeaux", sector=SECTOR, position=20)
    # The coverage only has the flags with dates: the others are shown too.
    yield from datasets_of([DOMAIN])
    source = Dataset.objects.filter(coverage__domain=DOMAIN).first()
    if source:
        flags = TerritoryEmblem.objects.current().filter(kind=EmblemKind.FLAG).order_by()
        keys = flags.values_list("territory_id", flat=True).distinct()
        yield from world.entries(("emblems", source.code, key, None, None, None) for key in keys)
