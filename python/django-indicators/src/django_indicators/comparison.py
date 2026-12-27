"""Compare two series to find mistakes, without ever changing or mixing them."""

from dataclasses import dataclass
from decimal import Decimal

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


def compare_series(reference, other, *, tolerance: Decimal) -> Comparison:
    """Compare the current figures of two series, period by period.

    Differences of scope are not gaps: the unit, the breakdown and the population must be the
    same, and only figures for exactly the same period are compared. ``tolerance`` is a share of
    the reference: ``Decimal("0.01")`` for 1 %.
    """
    if reason := _different_scope(reference, other):
        return Comparison(Outcome.NOT_COMPARABLE, reason)
    expected, found = _figures(reference), _figures(other)
    periods = [period for period in expected if period in found]
    if not periods:
        return Comparison(Outcome.NOT_COMPARABLE, "No figure for the same period.")
    largest, gaps = Decimal(0), []
    for period in periods:
        share = _share(expected[period], found[period])
        largest = max(largest, share)
        if share > tolerance:
            gaps.append(f"{period}: {expected[period]:f} / {found[period]:f} ({share:.2%})")
    lines = gaps[:_SHOWN]
    if len(gaps) > _SHOWN:
        lines.append(f"and {len(gaps) - _SHOWN} more")
    return Comparison(
        Outcome.GAP if gaps else Outcome.AGREEMENT,
        "\n".join(lines),
        len(periods),
        len(gaps),
        largest.quantize(_STEP),
    )


def _different_scope(reference, other):
    if reference.indicator_id != other.indicator_id or reference.subject_id != other.subject_id:
        raise ValueError("Only series of the same indicator and subject can be compared.")
    if reference.dimensions_key != other.dimensions_key:
        return "The breakdowns differ."
    if reference.unit_id != other.unit_id:
        return f"The units differ: {reference.unit} / {other.unit}."
    if reference.population != other.population:
        stated = [series.population or "not stated" for series in (reference, other)]
        return f"The populations differ: {stated[0]} / {stated[1]}."
    return ""


def _figures(series):
    current = series.observations.current().filter(value__isnull=False)
    return {str(o.valid): o.value for o in current.order_by("valid_from_earliest", "pk")}


def _share(expected, found):
    if expected == found:
        return Decimal(0)
    return abs(found - expected) / abs(expected) if expected else Decimal(1)
