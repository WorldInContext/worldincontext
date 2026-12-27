"""What every provider of companies yields, whatever its country and the format of its source."""

from dataclasses import dataclass
from decimal import Decimal

from django_temporal_core import TemporalRange

#: The registers. Add the one of another country here, and nothing else.
CODE_SCHEMES = {
    "siren": "SIREN (France)",
    "cik": "CIK (SEC, États-Unis)",
    "lei": "LEI (monde)",
    "wikidata": "Wikidata",
}
#: What can be said of a company.
PROPERTIES = {
    "name": "Nom",
    "activity": "Activité",
    "legal-form": "Forme juridique",
    "workforce": "Effectif",
}
HEADQUARTERS = "headquarters"


@dataclass(frozen=True, kw_only=True)
class Said:
    """The value of one of ``PROPERTIES`` over a period."""

    property: str
    value: str
    valid: TemporalRange
    #: What ``value`` means when it is a code.
    label: str = ""
    #: To sort: a quantity, or the lower bound of a bracket.
    number: Decimal | None = None


@dataclass(frozen=True, kw_only=True)
class Headquarters:
    """Only the town and a position: never a street, which may be somebody's home."""

    valid: TemporalRange
    #: ISO 3166-1 alpha-2.
    country: str = ""
    place: str = ""
    place_code: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    #: The position is that of the town.
    is_approximate: bool = False


@dataclass(frozen=True, kw_only=True)
class CompanyRecord:
    """A legal person. Never yield a sole trader: their name and address are private."""

    #: Identity in the source, the same from one edition to the next.
    key: str
    label: str
    #: Pairs of a scheme and a code, the most reliable first: companies are crossed by them.
    codes: tuple[tuple[str, str], ...]
    #: From the creation to the closure. None if the source knows neither.
    life: TemporalRange | None = None
    said: tuple[Said, ...] = ()
    headquarters: tuple[Headquarters, ...] = ()
