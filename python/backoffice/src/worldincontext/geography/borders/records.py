"""What every provider of borders yields, whatever the format of its source."""

from dataclasses import dataclass, field
from typing import Any

from django_temporal_core import TemporalRange


@dataclass(frozen=True, kw_only=True)
class KnownTerritory:
    """A territory that another source has already recorded, by its code or its identity there."""

    #: ISO 3166-1 alpha-3 code of a country of today.
    country: str = ""
    #: Wikidata item of a territory that no longer exists.
    wikidata: str = ""
    #: Code of the pipeline that recorded it, and its identity in that source.
    source: str = ""
    key: str = ""
    #: Code of one of ``setup.CODE_SCHEMES``. Several territories can have it, one after the other.
    scheme: str = ""
    code: str = ""


@dataclass(frozen=True, kw_only=True)
class OfficialOutline:
    """The outline of a country according to its own administration, in one or several parts.

    ``country`` or ``wikidata`` says which territory it is.
    """

    valid: TemporalRange
    #: ISO 3166-1 alpha-3 code of a country of today.
    country: str = ""
    #: Wikidata item of a territory that no longer exists.
    wikidata: str = ""
    #: GeoJSON geometries in WGS 84, such as one for each region.
    parts: tuple[dict[str, Any], ...]


@dataclass(frozen=True, kw_only=True)
class BorderRecord:
    """A territory over a period during which nothing said here changes."""

    #: Identity of the territory in the source, the same from one period to the next.
    territory: str | KnownTerritory
    label: str
    valid: TemporalRange
    #: A GeoJSON geometry in WGS 84.
    geometry: dict[str, Any]
    #: Kind of territory, one of the keys of ``setup.TERRITORY_TYPES``.
    type: str
    #: Usual names by language.
    names: dict[str, str] = field(default_factory=dict)
    #: External codes by scheme, among ``setup.CODE_SCHEMES``.
    codes: dict[str, str] = field(default_factory=dict)
    #: True for a set of territories, such as an empire with its colonies. It covers others,
    #: so it is not drawn with them.
    is_group: bool = False
    #: Groups, divisions or countries this territory belongs to.
    part_of: tuple[str | KnownTerritory, ...] = ()
    #: 0 for a country, otherwise its level among the divisions of a country: see
    #: ``setup.LEVELS``.
    level: int = 0
    #: Perspective of its outline, if it is not the one of its level.
    perspective: str = ""
