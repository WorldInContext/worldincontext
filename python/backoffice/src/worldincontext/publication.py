"""Say what the API may show: that whose source is published for that day."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import groupby

from django.db import transaction
from django_data_coverage.models import CoverageRecord, Dataset, Stage
from django_indicators.models import Observation

from worldincontext.territories import KIND


def dataset_of(source):
    """The dataset of a source, with the same code and the same words."""
    dataset, _ = Dataset.objects.update_or_create(
        code=source.code,
        defaults={
            "name": source.name[:200],
            "source": source.publisher,
            "url": source.url,
            "license": source.license,
        },
    )
    return dataset


def cover(dataset, domain, periods):
    """Publish ``dataset`` for the days on which it knows something of a territory.

    ``periods`` gives the key of a territory, a first day and the day after the last one. A day
    that is None has no limit. The periods of a territory can overlap.
    """
    known = defaultdict(list)
    for key, start, end in periods:
        known[str(key)].append((start, end))
    dataset.replace_coverage(
        CoverageRecord(
            domain=domain,
            subject_kind=KIND,
            subject_key=key,
            valid_from=start,
            valid_to=end,
            stage=Stage.PUBLISHED,
        )
        for key, days in known.items()
        for start, end in merged(days)
    )


def merged(periods):
    """The same days in as few periods as possible. A day that is None has no limit."""
    found = []
    for start, end in sorted((start or date.min, end or date.max) for start, end in periods):
        if found and start <= found[-1][1]:
            found[-1] = found[-1][0], max(found[-1][1], end)
        else:
            found.append((start, end))
    return [
        (None if start == date.min else start, None if end == date.max else end)
        for start, end in found
    ]


@transaction.atomic
def publish(source, *, granularity, stage=Stage.PUBLISHED):
    """Recompute the coverage of ``source`` from its current figures.

    The dataset has the code of the source: the API relies on it to refuse the figures of a
    source that is not published, even when another source opens the same profile.

    The domain is the code of the indicator, so that each one has its own days and gaps. Figures
    that follow each other are one period: there are millions of them.
    ``granularity`` is the level of all the subjects, or the level of each one by key.
    """
    dataset = dataset_of(source)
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
    known = defaultdict(set)
    for _, rows in groupby(figures, key=lambda row: row[0]):
        for *subject, start, end in _periods(rows):
            known[tuple(subject)].add((start, end))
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
        for (domain, kind, key), days in sorted(known.items())
        for start, end in merged(days)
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
