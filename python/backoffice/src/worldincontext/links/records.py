"""What every provider of links yields, whatever the format of its source."""

from dataclasses import dataclass
from datetime import date

from django_temporal_core import TemporalRange

from worldincontext.population.records import ISO

#: The scheme of an organization of several countries, known by its Wikidata item.
ORGANIZATION = "organization"


@dataclass(frozen=True)
class Partner:
    """One end of a link: a country by one of its codes, or an organization."""

    code: str
    label: str
    #: ``ISO``, ``WIKIDATA`` for a former country, or ``ORGANIZATION``.
    scheme: str = ISO


@dataclass(frozen=True, kw_only=True)
class LinkRecord:
    #: Identity of the link in the source, the same from one edition to the next.
    key: str
    #: Code of one of the kinds of the pipeline.
    kind: str
    origin: Partner
    destination: Partner
    valid: TemporalRange
    #: In the unit of the kind. None if it has none.
    value: int | None = None
    #: Tells apart two links of the same kind and period.
    code: str = ""
    title: str = ""
    evidence: str = ""
    published_on: date | None = None
