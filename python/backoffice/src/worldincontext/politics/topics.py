from django.db.models import Count, DateField, Exists, Max, Min, OuterRef
from django.db.models.functions import Cast
from django_parliament.models import Ballot, Sitting, Source, Speech, TextStep

from worldincontext.government.topics import SECTOR
from worldincontext.progress.collect import YEAR, TopicInfo, sources_of

_TOPICS = {
    "ballots": "Votes au parlement",
    "laws": "Lois",
    "debates": "Débats au parlement",
}


def collect(world):
    for position, (code, name) in enumerate(_TOPICS.items()):
        yield TopicInfo(
            code=code, name=name, sector=SECTOR, position=110 + position, recent_days=YEAR
        )
    yield from sources_of(Source.objects.all())
    ballots = Ballot.objects.current()
    laws = TextStep.objects.filter(kind=TextStep.Kind.ENACTED, text__same_as=None)
    sittings = Sitting.objects.filter(Exists(Speech.objects.filter(sitting=OuterRef("pk"))))
    for topic, rows, chamber, source, day, counted in (
        ("ballots", ballots, "legislature__chamber", "source", "valid_from_earliest", "pk"),
        ("laws", laws, "text__chamber", "text__source", "happened_on", "text"),
        ("debates", sittings, "chamber", "source", "starts_at", "pk"),
    ):
        found = (
            rows.filter(**{f"{chamber}__place_kind": "territory"})
            .order_by()
            .values_list(f"{source}__code", f"{chamber}__place_key")
            .annotate(
                start=Min(Cast(day, DateField())),
                stop=Max(Cast(day, DateField())),
                counted=Count(counted, distinct=True),
            )
        )
        yield from world.entries((topic, *row) for row in found)
