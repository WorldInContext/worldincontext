"""One topic for each theme of the links, such as trade: a new one appears by itself."""

from datetime import timedelta

from django.db.models import Count, Max, Min, Q
from django.utils.text import slugify
from django_links.models import Kind, Link

from worldincontext.links.records import (
    BUILT_MONUMENT,
    FORTUNE,
    FOUNDED,
    LEADS,
    OWNS,
    OWNS_MONUMENT,
    PUBLISHES,
    RANKED,
    RUNS_MONUMENT,
    SPONSORS_MONUMENT,
)
from worldincontext.progress.collect import YEAR, TopicInfo
from worldincontext.themes import ECONOMY, POLITICS, POPULATION, TOURISM

#: The media and the fortunes have a topic of their own, in their own package. The monuments too:
#: their owners are only a part of what is known of them.
ELSEWHERE = (
    *(OWNS, PUBLISHES, FORTUNE, RANKED, FOUNDED, LEADS),
    *(OWNS_MONUMENT, RUNS_MONUMENT, BUILT_MONUMENT, SPONSORS_MONUMENT),
)
#: By theme of the links. The others are between states.
SECTORS = {"Commerce": ECONOMY, "Aide": ECONOMY, "Migrations": POPULATION, "Voyages": TOURISM}


def collect(world):
    topics, kinds = {}, {}
    for kind in Kind.objects.exclude(code__in=ELSEWHERE).order_by("position", "code"):
        name = kind.theme or kind.name
        kinds[kind.code] = code = f"links:{slugify(name)}"
        # Links without a value, such as an alliance or sanctions, are not for every country.
        has_figures = bool(kind.unit)
        if code not in topics:
            topics[code] = TopicInfo(
                code=code,
                name=name,
                sector=SECTORS.get(name, POLITICS),
                # After the subjects of the country itself.
                position=900 + kind.position,
                is_expected=has_figures,
                recent_days=3 * YEAR if has_figures else None,
            )
    yield from topics.values()
    yield from world.entries(rows_of(kinds))


def rows_of(kinds):
    """The links of each territory, for ``World.entries``. ``kinds`` gives the topic of a kind."""
    links = Link.objects.current().filter(source__is_published=True, kind__code__in=kinds)
    for end in ("origin", "destination"):
        rows = (
            links.filter(**{f"{end}__kind": "territory"})
            .order_by()
            .values_list("kind__code", "source__code", f"{end}__key")
            .annotate(
                start=Min("valid_from_earliest"),
                stop=Max("valid_to_latest"),
                endless=Count("pk", filter=Q(valid_to_latest=None)),
                links=Count("pk"),
            )
        )
        for kind, source, key, first, stop, endless, count in rows:
            last = None if endless else stop - timedelta(days=1)
            yield kinds[kind], source, key, first, last, count
