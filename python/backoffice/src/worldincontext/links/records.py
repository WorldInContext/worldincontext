"""What every provider of links yields, whatever the format of its source."""

from dataclasses import dataclass
from datetime import date

from django_temporal_core import TemporalRange

from worldincontext.society.population.records import ISO

#: The scheme of an organization of several countries, known by its Wikidata item.
ORGANIZATION = "organization"
#: A newspaper, a channel, a radio or a news site, and a person who owns some of them.
MEDIA, PERSON = "media", "person"
#: The parties that are not on the map: the code of the source is their key.
OFF_THE_MAP = (ORGANIZATION, MEDIA, PERSON)


@dataclass(frozen=True)
class Partner:
    """One end of a link: a country by one of its codes, or something that is not on the map."""

    code: str
    label: str
    #: ``ISO``, ``WIKIDATA`` for a former country, or one of ``OFF_THE_MAP``.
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
