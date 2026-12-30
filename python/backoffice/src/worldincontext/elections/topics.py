from django.db.models import Count, Max, Min
from django_elections.models import Election, Kind, Source

from worldincontext.government.topics import SECTOR
from worldincontext.progress.collect import YEAR, TopicInfo, sources_of


def collect(world):
    # Most assemblies are elected for five years at most.
    yield TopicInfo(
        code="elections", name="Élections", sector=SECTOR, position=120, recent_days=5 * YEAR
    )
    yield TopicInfo(
        code="referendums", name="Référendums", sector=SECTOR, position=121, is_expected=False
    )
    yield from sources_of(Source.objects.filter(is_published=True))
    elections = Election.objects.filter(source__is_published=True, place_kind="territory")
    for topic, chosen in (
        ("elections", elections.exclude(kind=Kind.REFERENDUM)),
        ("referendums", elections.filter(kind=Kind.REFERENDUM)),
    ):
        rows = (
            chosen.order_by()
            .values_list("source__code", "place_key")
            .annotate(first=Min("held_on"), last=Max("held_on"), elections=Count("pk"))
        )
        yield from world.entries((topic, *row) for row in rows)
