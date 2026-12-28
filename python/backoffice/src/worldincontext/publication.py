"""Say which figures the API may show: those whose source is published for that day."""

from datetime import timedelta
from itertools import groupby

from django.db import transaction
from django_data_coverage.models import CoverageRecord, Dataset, Stage
from django_indicators.models import Observation


@transaction.atomic
def publish(source, *, granularity, stage=Stage.PUBLISHED):
    """Recompute the coverage of ``source`` from its current figures.

    The dataset has the code of the source: the API relies on it to refuse the figures of a
    source that is not published, even when another source opens the same profile.

    The domain is the code of the indicator, so that each one has its own days and gaps.
    ``granularity`` is the level of all the subjects, or the level of each one by key.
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
    figures = observations.order_by("series_id", "valid_from_earliest").values_list(
        "series_id",
        "series__indicator__code",
        "series__subject__kind",
        "series__subject__key",
        "valid_from_latest",
        "valid_to_earliest",
        "valid_from_precision",
        "valid_to_precision",
    )
    # Two series of a source can cover the same days of a subject.
    periods = {
        period for _, rows in groupby(figures, key=lambda row: row[0]) for period in _periods(rows)
    }
    dataset.replace_coverage(
        CoverageRecord(
            domain=domain,
            subject_kind=kind,
            subject_key=key,
            granularity=granularity if isinstance(granularity, str) else granularity[key],
            valid_from=start,
            valid_to=end,
            stage=stage,
        )
        for domain, kind, key, start, end in sorted(periods, key=str)
    )
    return dataset


def _periods(rows):
    """The days on which each figure of one series applies, and can be shown."""
    rows = list(rows)
    for (_, domain, kind, key, start, end, *precisions), following in zip(
        rows, [*rows[1:], None], strict=True
    ):
        # Only the days on which the figure certainly applies.
        if "unknown" in precisions or not (start is None or end is None or start < end):
            continue
        if precisions == ["day", "day"] and end - start == timedelta(days=1):
            # It stands until the next one, for a year at most: see figures.sql.
            end = _a_year_after(start)
            if following and following[4]:
                end = min(end, max(following[4], start + timedelta(days=1)))
        yield domain, kind, key, start, end


def _a_year_after(day):
    if (day.month, day.day) == (2, 29):
        return day.replace(year=day.year + 1, day=28)
    return day.replace(year=day.year + 1)
