"""Say which figures the API may show: those whose source is published for that day."""

from django.db import transaction
from django.db.models import Min
from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset, Stage
from django_indicators.models import Observation
from django_parliament.models import Ballot, Chamber


@transaction.atomic
def publish(source, *, domain, granularity, stage=Stage.PUBLISHED):
    """Recompute the coverage of ``source`` from its current figures.

    The dataset has the code of the source: the API relies on it to refuse the figures of a
    source that is not published, even when another source opens the same profile.

    A source belongs to one domain: publishing it in another one replaces the first.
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
    observations = Observation.objects.current().filter(series__source=source)
    # Only the days on which the figure certainly applies.
    periods = observations.values_list(
        "series__subject__kind",
        "series__subject__key",
        "valid_from_latest",
        "valid_to_earliest",
        "valid_from_precision",
        "valid_to_precision",
    )
    dataset.replace_coverage(
        CoverageRecord(
            domain=domain,
            subject_kind=kind,
            subject_key=key,
            granularity=granularity,
            valid_from=start,
            valid_to=end,
            stage=stage,
        )
        for kind, key, start, end, *precisions in periods.distinct()
        if "unknown" not in precisions and (start is None or end is None or start < end)
    )
    return dataset


@transaction.atomic
def publish_parliament(source):
    """Open the political life of the places whose chambers have ballots from ``source``.

    From the first ballot on, without end: between two sittings, the last ballots stay the
    ones to show.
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
        day = ballots.aggregate(day=Min("valid_from_earliest"))["day"]
        if day:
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
