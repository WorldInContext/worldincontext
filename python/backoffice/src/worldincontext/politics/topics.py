from django.db.models import Count, DateField, Exists, Max, Min, OuterRef
from django.db.models.functions import Cast
from django_parliament.models import Ballot, Sitting, Source, Speech, TextStep

from worldincontext.progress.collect import YEAR, TopicInfo, sources_of
from worldincontext.themes import POLITICS

_TOPICS = {
    "ballots": "Votes au parlement",
    "laws": "Lois",
    "debates": "Débats au parlement",
}

DECLARATIONS = "declarations"
#: The country is that of a chamber where the person voted: a declaration does not name it.
_DECLARED = """
    SELECT
        source.code, vote.place_key, min(declaration.filed_on), max(declaration.filed_on), count(*)
    FROM django_parliament_declaration AS declaration
    JOIN django_parliament_source AS source ON source.id = declaration.source_id
    CROSS JOIN LATERAL (
        SELECT chamber.place_key
        FROM django_parliament_vote AS cast_vote
        JOIN django_parliament_ballot AS ballot ON ballot.id = cast_vote.ballot_id
        JOIN django_parliament_legislature AS legislature ON legislature.id = ballot.legislature_id
        JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
        WHERE cast_vote.participant_id = declaration.participant_id
          AND chamber.place_kind = 'territory'
        LIMIT 1
    ) AS vote
    GROUP BY source.code, vote.place_key
"""


def collect(world):
    for position, (code, name) in enumerate(_TOPICS.items()):
        yield TopicInfo(
            code=code, name=name, sector=POLITICS, position=110 + position, recent_days=YEAR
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
    yield TopicInfo(
        code=DECLARATIONS,
        name="Intérêts déclarés par les élus",
        sector=POLITICS,
        position=113,
        # Few countries ask for them, and fewer publish them.
        is_expected=False,
    )
    yield from world.entries((DECLARATIONS, *row) for row in world.query(_DECLARED))
