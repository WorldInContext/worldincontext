"""What every provider of population yields, whatever the format of its source."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django_temporal_core import TemporalRange


@dataclass(frozen=True, kw_only=True)
class PopulationRecord:
    #: Identity of the figure in the source, the same from one edition to the next.
    key: str
    #: ISO 3166-1 alpha-3 code of the country today.
    country: str
    label: str
    valid: TemporalRange
    value: Decimal
    #: One of ``ObservationStatus``.
    status: str = "reported"
    #: Who is counted.
    population: str
    published_on: date


def on_first_day(year):
    """The period of a figure given for 1 January."""
    return TemporalRange(date(year, 1, 1), date(year, 1, 1) + timedelta(days=1))
