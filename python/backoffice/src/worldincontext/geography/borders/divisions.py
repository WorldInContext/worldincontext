"""The parts of a country, at every level: what the providers of divisions have in common."""

import json
from dataclasses import dataclass, field, replace
from datetime import date

from data_bridge import Rejection
from django_geography_core.models import TerritoryCode
from django_temporal_core import PartialDate, TemporalRange

from .coverage import recorded_territories
from .facts import intersect, subtract
from .records import BorderRecord, KnownTerritory


@dataclass(frozen=True, kw_only=True)
class Statement:
    """What is said of a division from one day to another, which is excluded."""

    start: date
    end: date | None = None
    names: dict[str, str] = field(default_factory=dict)
    codes: dict[str, str] = field(default_factory=dict)
    part_of: tuple[str | KnownTerritory, ...] = ()


def division_records(territory, *, label, level, type, outlines, statements=(), perspective=""):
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
                perspective=perspective,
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
    """Replace each ``KnownTerritory`` by the territory already recorded.

    A code can pass from one territory to another: there is then one record for each.
    """
    found, holders = {}, {}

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
        yield from _split(
            replace(
                record,
                territory=resolve(record.territory),
                part_of=tuple(
                    parent if getattr(parent, "scheme", "") else resolve(parent)
                    for parent in record.part_of
                ),
            ),
            holders,
        )


def _split(record, holders):
    """The same record, for each territory that had in turn the codes of its parents."""
    parent = next((p for p in record.part_of if isinstance(p, KnownTerritory)), None)
    if parent is None:
        yield record
        return
    if parent not in holders:
        codes = TerritoryCode.objects.current().filter(scheme__key=parent.scheme, code=parent.code)
        holders[parent] = [(code.valid, code.territory_id) for code in codes.order_by("pk")]
    others = tuple(other for other in record.part_of if other != parent)
    parts = [
        (shared, (*others, territory_id))
        for valid, territory_id in holders[parent]
        if (shared := intersect(record.valid, valid))
    ]
    covered = [valid for valid, _ in parts]
    parts += [(valid, others) for valid in subtract(record.valid, covered)]
    for valid, part_of in parts:
        yield from _split(replace(record, valid=valid, part_of=part_of), holders)


def find_territory(known):
    """The territory that another source has recorded."""
    if known.source:
        recorded = recorded_territories(known.source, known.key)
        if known.key not in recorded:
            raise LookupError(f"{known.source} has no territory {known.key}: import it first.")
        return recorded[known.key]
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
