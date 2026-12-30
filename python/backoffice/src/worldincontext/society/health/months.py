"""Bring the daily counts of an epidemic to months, and to the size of the population."""

from datetime import timedelta
from decimal import Decimal

from data_bridge import Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

_TENTH = Decimal("0.1")


def next_month(day):
    return (day.replace(day=1) + timedelta(days=31)).replace(day=1)


def ends_of_months(days):
    """The last day of each month that ``days`` go through to its end."""
    return sorted({day for day in days if next_month(day) == day + timedelta(days=1)})


def of_each_month(totals, ends, *, keep_last=False):
    """What was added during each month, from ``totals``: the total since the start, by day.

    Many sources repeat the last total of a place that no longer reports. Nothing then tells a
    month without any case from a month without news: the months after the last change are left out,
    unless ``keep_last`` says that the source was still counting.
    """
    added, before = {}, 0
    for end in ends:
        added[end], before = totals[end] - before, totals[end]
    while added and not keep_last and not added[max(added)]:
        del added[max(added)]
    return added


def rates(code, scheme, label, added, residents, counted):
    """The records of a place, per 100,000 residents, from the count of each month."""
    for end, count in added.items():
        key = f"{scheme}/{code}/{end:%Y-%m}"
        if count < 0:
            yield Rejection(
                key, f"{label}: the source took back {-count} more than it added that month."
            )
            continue
        yield PopulationRecord(
            key=key,
            country=code,
            scheme=scheme,
            label=label,
            valid=TemporalRange(end.replace(day=1), next_month(end)),
            value=(Decimal(count) * 100_000 / residents).quantize(_TENTH),
            population=counted,
        )
