"""Find what is expected and that no dataset has published."""

from collections import defaultdict
from datetime import date

from .models import CoverageRecord, Stage


def missing_periods(domain, subject_kind, expected, *, granularity="", using=None):
    """Yield ``(subject_key, start, end)`` for each period of ``expected`` without published data.

    ``expected`` gives the same triples: for each subject, when data should exist. ``None`` is
    no limit, as in the coverage. Only complete data counts, whoever may see it. Periods without
    data that follow each other are not merged if they were expected separately.
    """
    records = CoverageRecord.objects.using(using).filter(
        domain=domain, subject_kind=subject_kind, stage=Stage.PUBLISHED, is_complete=True
    )
    if granularity:
        records = records.filter(granularity=granularity)
    covered = defaultdict(set)
    for key, start, end in records.values_list("subject_key", "valid_from", "valid_to"):
        covered[key].add((start or date.min, end or date.max))
    for key, start, end in expected:
        missing_from, stop = start or date.min, end or date.max
        for first, last in sorted(covered[key]):
            if first >= stop:
                break
            if first > missing_from:
                yield key, _limit(missing_from), first
            missing_from = max(missing_from, last)
        if missing_from < stop:
            yield key, _limit(missing_from), _limit(stop)


def _limit(day):
    return None if day in (date.min, date.max) else day
