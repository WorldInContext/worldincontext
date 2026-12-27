"""Compare two series to find mistakes, without ever changing or mixing them."""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django_temporal_core import TemporalRange

from .models import SeriesComparison

Outcome = SeriesComparison.Outcome
_SHOWN = 10
_STEP = Decimal("0.000001")


@dataclass(frozen=True)
class Comparison:
    """The result fields of ``SeriesComparison``."""

    outcome: Outcome
    detail: str = ""
    compared: int = 0
    gaps: int = 0
    largest_gap: Decimal | None = None


@dataclass(frozen=True, kw_only=True)
class SamePopulation:
    """States that two series count the same population, although they word it differently.

    The code cannot know it: whoever writes it has checked the documentation of both sources.
    """

    #: Why they can be compared, and any small difference that is known. Shown with the result.
    reason: str
    #: Calendar year of the first figures to compare, if the scopes differed before.
    since: int | None = None
    #: The reference is given for 1 January, the other for the year: the mean of two consecutive
    #: 1 January figures is compared.
    mean_of_januaries: bool = False


def compare_series(
    reference, other, *, tolerance: Decimal, same_population: SamePopulation | None = None
) -> Comparison:
    """Compare the current figures of two series, period by period.

    Differences of scope are not gaps: the unit, the breakdown and the population must be the
    same, and only figures for exactly the same period are compared. ``tolerance`` is a share of
    the reference: ``Decimal("0.01")`` for 1 %. ``same_population`` allows comparing populations
    that are worded differently; its reason then starts the detail.
    """
    if reason := _different_scope(reference, other, same_population):
        return Comparison(Outcome.NOT_COMPARABLE, reason)
    since = same_population.since if same_population else None
    expected, found = _figures(reference, since), _figures(other, since)
    if same_population and same_population.mean_of_januaries:
        expected = _means_of_januaries(expected)
    periods = [period for period in expected if period in found]
    if not periods:
        return Comparison(Outcome.NOT_COMPARABLE, "No figure for the same period.")
    largest, gaps = Decimal(0), []
    for period in periods:
        share = _share(expected[period], found[period])
        largest = max(largest, share)
        if share > tolerance:
            gaps.append(f"{period}: {expected[period]:f} / {found[period]:f} ({share:.2%})")
    lines = [same_population.reason] if same_population else []
    lines += gaps[:_SHOWN]
    if len(gaps) > _SHOWN:
        lines.append(f"and {len(gaps) - _SHOWN} more")
    return Comparison(
        Outcome.GAP if gaps else Outcome.AGREEMENT,
        "\n".join(lines),
        len(periods),
        len(gaps),
        largest.quantize(_STEP),
    )


def _different_scope(reference, other, same_population):
    if reference.indicator_id != other.indicator_id or reference.subject_id != other.subject_id:
        raise ValueError("Only series of the same indicator and subject can be compared.")
    if reference.dimensions_key != other.dimensions_key:
        return "The breakdowns differ."
    if reference.unit_id != other.unit_id:
        return f"The units differ: {reference.unit} / {other.unit}."
    if not same_population and reference.population != other.population:
        stated = [series.population or "not stated" for series in (reference, other)]
        return f"The populations differ: {stated[0]} / {stated[1]}."
    return ""


def _figures(series, since):
    current = series.observations.current().filter(value__isnull=False)
    if since:
        current = current.filter(valid_from_earliest__year__gte=since)
    return {o.valid: o.value for o in current.order_by("valid_from_earliest", "pk")}


def _means_of_januaries(figures):
    """The mean of each year whose first day and next 1 January both have a figure."""
    means = {}
    for period, value in figures.items():
        day = period.start.earliest
        if period != _one_day(day) or (day.month, day.day) != (1, 1):
            continue
        following = figures.get(_one_day(day.replace(year=day.year + 1)))
        if following is not None:
            means[TemporalRange.whole_year(day.year)] = (value + following) / 2
    return means


def _one_day(day):
    return TemporalRange(day, day + timedelta(days=1)) if day else None


def _share(expected, found):
    if expected == found:
        return Decimal(0)
    return abs(found - expected) / abs(expected) if expected else Decimal(1)
