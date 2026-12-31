"""What every provider of figures yields, whatever they count and the format of their source."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django_temporal_core import TemporalRange

from worldincontext.territories import ISO


@dataclass(frozen=True, kw_only=True)
class FigureRecord:
    #: Identity of the figure in the source, the same from one edition to the next.
    key: str
    #: Code of the country: ISO 3166-1 alpha-3 for a country of today, or its Wikidata item for
    #: a former one, which has no such code. For a part of a country, its official code.
    country: str
    scheme: str = ISO
    label: str
    valid: TemporalRange
    #: None if ``status`` says why there is no figure.
    value: Decimal | None
    #: One of ``ObservationStatus``.
    status: str = "reported"
    #: Who is counted.
    population: str
    #: None if the source does not say.
    published_on: date | None = None
    #: Parts of a country only: the day when the code had this meaning, if it is not the first
    #: day of the figure.
    coded_on: date | None = None
    #: Pairs of codes, from dimension to value, for a part of the total: see ``Amount`` in
    #: ``worldincontext.economy.finances``.
    dimensions: tuple[tuple[str, str], ...] = ()


def on_first_day(year):
    """The period of a figure given for 1 January."""
    return TemporalRange(date(year, 1, 1), date(year, 1, 1) + timedelta(days=1))
