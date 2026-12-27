"""The parts of a country, at every level: what the providers of divisions have in common."""

import json
from dataclasses import dataclass, field, replace
from datetime import date

from data_bridge import Rejection
from django_geography_core.models import TerritoryCode
from django_temporal_core import PartialDate, TemporalRange

from .records import BorderRecord, KnownTerritory


@dataclass(frozen=True, kw_only=True)
class Statement:
    """What is said of a division from one day to another, which is excluded."""

    start: date
    end: date | None = None
    names: dict[str, str] = field(default_factory=dict)
    codes: dict[str, str] = field(default_factory=dict)
    part_of: tuple[str | KnownTerritory, ...] = ()


def division_records(territory, *, label, level, type, outlines, statements=()):
    """Yield the records of one division.

    ``outlines`` are (first day, first day after or None, surface in WGS 84). Nothing is said for
    the days without an outline.
    """
    for start, end, surface in outlines:
        geometry = json.loads(surface.geojson)
        days = {day for said in statements for day in (said.start, said.end) if day}
        cuts = [start, *sorted(day for day in days if start < day and (not end or day < end))]
        for first, following in zip(cuts, [*cuts[1:], end], strict=True):
            said = [s for s in statements if s.start <= first and (not s.end or s.end > first)]
            yield BorderRecord(
                territory=territory,
                label=label,
                level=level,
                type=type,
                valid=TemporalRange(
                    PartialDate.day(first),
                    PartialDate.day(following) if following else PartialDate.open(),
                ),
                geometry=geometry,
                names={language: name for s in said for language, name in s.names.items()},
                codes={scheme: code for s in said for scheme, code in s.codes.items()},
                part_of=tuple(dict.fromkeys(parent for s in said for parent in s.part_of)),
            )


def recognize(records):
    """Replace each ``KnownTerritory`` by the territory already recorded."""
    found = {}

    def resolve(reference):
        if not isinstance(reference, KnownTerritory):
            return reference
        if reference not in found:
            found[reference] = find_territory(reference)
        return found[reference]

    for record in records:
        if isinstance(record, Rejection):
            yield record
            continue
        yield replace(
            record,
            territory=resolve(record.territory),
            part_of=tuple(resolve(parent) for parent in record.part_of),
        )


def find_territory(known):
    """The territory that a source of the whole world has recorded under a code."""
    codes = TerritoryCode.objects.current()
    if known.country:
        codes = codes.filter(
            scheme__key="iso-3166-1-alpha-3", code=known.country, valid_to_latest=None
        )
    else:
        codes = codes.filter(scheme__key="wikidata", code=known.wikidata)
    found = codes.order_by("pk").values_list("territory_id", flat=True).first()
    if found is None:
        raise LookupError(
            f"No territory has the code {known.country or known.wikidata}: "
            "import the borders of the world first."
        )
    return found
