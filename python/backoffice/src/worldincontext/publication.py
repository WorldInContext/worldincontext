"""Say which figures the API may show: those whose source is published for that day."""

from django.db import transaction
from django_data_coverage.models import CoverageRecord, Dataset, Stage
from django_indicators.models import Observation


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
