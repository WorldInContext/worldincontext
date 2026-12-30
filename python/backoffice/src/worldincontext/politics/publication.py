"""Say from which day the political life of a place can be consulted."""

from django.db import transaction
from django.db.models import Min
from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset, Stage
from django_parliament.models import Ballot, Chamber, TextStep


@transaction.atomic
def publish_parliament(source):
    """Open the political life of the places whose chambers have ballots or laws from ``source``.

    From the first one on, without end: between two sittings, the last ones stay those to show.
    """
    dataset, _ = Dataset.objects.update_or_create(
        code=source.code,
        defaults={
            "name": source.name[:200],
            "source": source.publisher,
            "url": source.url,
            "license": source.license,
        },
    )
    CoveragePolicy.objects.get_or_create(
        domain="politics", capability="open_profile", granularity="country"
    )
    chambers = Chamber.objects.exclude(place_key="").values_list("pk", "place_kind", "place_key")
    first_days = {}
    for pk, *place in chambers:
        ballots = Ballot.objects.current().filter(source=source, legislature__chamber=pk)
        laws = TextStep.objects.filter(
            kind=TextStep.Kind.ENACTED, text__source=source, text__chamber=pk
        )
        for days in (
            ballots.aggregate(day=Min("valid_from_earliest")),
            laws.aggregate(day=Min("happened_on")),
        ):
            if day := days["day"]:
                first_days[tuple(place)] = min(day, first_days.get(tuple(place), day))
    dataset.replace_coverage(
        [
            CoverageRecord(
                domain="politics",
                subject_kind=kind,
                subject_key=key,
                granularity="country",
                valid_from=day,
                stage=Stage.PUBLISHED,
            )
            for (kind, key), day in first_days.items()
        ]
    )
    return dataset
