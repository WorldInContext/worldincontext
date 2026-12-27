"""Turn border records into facts for django-geography-core."""

import json
from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

from data_bridge import Fact, Rejection
from django.contrib.gis.gdal import GDALException
from django.contrib.gis.geos import (
    GeometryCollection,
    GEOSException,
    GEOSGeometry,
    MultiPolygon,
    Polygon,
)
from django_geography_core.loading import (
    CodeFact,
    NameFact,
    RelationFact,
    ShapeFact,
    TerritoryFact,
    TypeFact,
)
from django_temporal_core import PartialDate, TemporalRange

from .setup import GROUPS, LEVELS, PART_OF, REFERENCE

WORLD = Polygon.from_bbox((-180, -90, 180, 90))
#: Repairing an outline may not change its area by more than this share.
_REPAIR_TOLERANCE = 0.01


class UnusableShape(Exception):
    pass


def border_facts(records, *, source, outlines="", since=date.min, until=None):
    """Yield the facts of ``records`` from ``since`` to ``until``, which is excluded.

    ``outlines`` is the perspective of the outlines, except those of groups and of the divisions
    of a country. A territory already recorded is given by its UUID.
    """
    labels, history, shapes = {}, defaultdict(list), defaultdict(list)
    for record in records:
        if isinstance(record, Rejection):
            yield record
            continue
        valid = clip(record.valid, since, until)
        if valid is None:
            continue
        labels[record.territory] = record.label
        perspective = GROUPS if record.is_group else LEVELS.get(record.level, REFERENCE)
        try:
            geometry = clean_geometry(record.geometry)
        except UnusableShape as error:
            yield Rejection(_shape_key(record.territory, valid), str(error))
        else:
            drawn_in = outlines if perspective == REFERENCE else perspective
            shapes[record.territory, drawn_in].append((valid, geometry))
        said = [("type", record.type, perspective)]
        said += [("name", language, name) for language, name in record.names.items() if name]
        said += [("code", scheme, code) for scheme, code in record.codes.items() if code]
        said += [
            ("part-of", whole, LEVELS.get(record.level, REFERENCE)) for whole in record.part_of
        ]
        for statement in said:
            history[record.territory, statement].append((valid, record.is_group))

    for (territory, perspective), versions in shapes.items():
        # A source may start a new period without moving the border: that is not a change.
        for valid, geometry in merge(versions):
            yield Fact(
                _shape_key(territory, valid),
                ShapeFact(
                    territory=territory_key(territory),
                    perspective=perspective,
                    geometry=geometry,
                    valid=valid,
                    source=source,
                ),
            )

    codes = defaultdict(list)
    for (territory, statement), periods in history.items():
        is_group = periods[0][1]
        for valid, _ in merge(periods):
            said = [str(part) for part in (statement[0], territory, *statement[1:])]
            if statement[0] == "part-of" and statement[2] == REFERENCE:
                said.pop()  # The keys of facts recorded before there were levels.
            key = "/".join((*said, str(valid.start)))
            common = {"valid": valid, "source": source}
            match statement:
                case "type", kind, perspective:
                    yield Fact(
                        key,
                        TypeFact(
                            territory=territory_key(territory),
                            type=kind,
                            perspective=perspective,
                            **common,
                        ),
                    )
                case "name", language, name:
                    yield Fact(
                        key,
                        NameFact(
                            territory=territory_key(territory),
                            language=language,
                            name=name,
                            **common,
                        ),
                    )
                case "part-of", whole, perspective:
                    yield Fact(
                        key,
                        RelationFact(
                            subject=territory_key(territory),
                            type=PART_OF,
                            object=territory_key(whole),
                            perspective=perspective,
                            **common,
                        ),
                    )
                case "code", scheme, code:
                    codes[scheme, code].append((key, territory, valid, is_group))

    kept = defaultdict(list)
    for (scheme, code), claims in codes.items():
        for claim in claims:
            key, territory, valid, _ = claim
            if rival := _rival(claim, claims):
                yield Rejection(key, f"{scheme} {code} also designates {labels[rival]}.")
                continue
            kept[territory].append((scheme, code, valid))
            yield Fact(
                key,
                CodeFact(
                    territory=territory_key(territory),
                    scheme=scheme,
                    code=code,
                    valid=valid,
                    source=source,
                ),
            )
    for territory, label in labels.items():
        if isinstance(territory, UUID):
            continue
        yield Fact(
            territory_key(territory), TerritoryFact(label=label, codes=tuple(kept[territory]))
        )


def territory_key(territory):
    """What the other facts call the territory: the key of its own fact, or its UUID."""
    return territory if isinstance(territory, UUID) else f"territory/{territory}"


def _shape_key(territory, valid):
    return f"shape/{territory}/{valid.start}"


def _rival(claim, claims):
    """Another territory with the same code at the same time, unless it is only its group."""
    _, territory, valid, is_group = claim
    for _, other, period, other_is_group in claims:
        if other == territory or (other_is_group and not is_group):
            continue
        if overlap(valid, period):
            return other
    return None


def overlap(one, other):
    """Whether both are certainly valid on a same day.

    During an uncertain year of transition, both are possible: that is not a conflict.
    """
    starts = (period.start.latest or date.min for period in (one, other))
    ends = (period.end.earliest or date.max for period in (one, other))
    return max(starts) < min(ends)


def clip(valid, since, until):
    """The part of ``valid`` between two exact days, or None if nothing is left."""
    start, end = valid.start, valid.end
    if start.earliest is None or start.earliest < since:
        start = PartialDate.day(since)
    if until and (end.latest is None or end.latest > until):
        end = PartialDate.day(until)
    if end.latest and start.earliest >= end.latest:
        return None
    return TemporalRange(start, end)


def merge(versions):
    """Join the (period, content) pairs that follow each other with the same content."""
    merged = []
    for valid, content in sorted(versions, key=lambda version: version[0].start.earliest):
        if merged and merged[-1][0].end == valid.start and merged[-1][1] == content:
            merged[-1] = (TemporalRange(merged[-1][0].start, valid.end), content)
        else:
            merged.append((valid, content))
    return merged


def intersect(one, other):
    """The period that both share, or None if they are not certain to share a day."""
    if not overlap(one, other):
        return None
    start = max(one.start, other.start, key=lambda bound: bound.earliest or date.min)
    end = min(one.end, other.end, key=lambda bound: bound.latest or date.max)
    return TemporalRange(start, end)


def subtract(valid, periods):
    """The parts of ``valid`` that none of ``periods`` covers."""
    left = [valid]
    for period in periods:
        left = [part for whole in left for part in _outside(whole, period)]
    return left


def _outside(whole, period):
    if not _possibly_overlap(whole, period):
        return [whole]
    parts = []
    if (whole.start.earliest or date.min) < (period.start.earliest or date.min):
        parts.append(TemporalRange(whole.start, period.start))
    if period.end.latest and (whole.end.latest or date.max) > period.end.latest:
        parts.append(TemporalRange(period.end, whole.end))
    return parts


def is_leftover(valid):
    """Whether what a better source leaves of a period only comes from the imprecision of years.

    A source that works by years says that West Germany ended during 1991. Once another one says
    3 October 1990, nothing is left to draw after that day.
    """
    if {valid.start.precision, valid.end.precision} <= {"day", "open"}:
        return False
    start, end = valid.start.latest, valid.end.earliest
    return bool(start and end) and end - start < timedelta(days=365)


def _possibly_overlap(one, other):
    starts = (period.start.earliest or date.min for period in (one, other))
    ends = (period.end.latest or date.max for period in (one, other))
    return max(starts) < min(ends)


def unite(parts):
    """Well-known binary of the surface made by GeoJSON geometries, such as regions."""
    try:
        shapes = [GEOSGeometry(json.dumps(part)) for part in parts]
        whole = GeometryCollection(*shapes).unary_union
    except (GEOSException, GDALException, ValueError, TypeError) as error:
        raise UnusableShape(f"Unreadable outline: {error}") from error
    return clean_geometry(json.loads(whole.geojson))


def clean_geometry(geojson):
    """Well-known binary of the polygons, repaired and limited to the world."""
    try:
        shape = GEOSGeometry(json.dumps(geojson))
    except (GEOSException, GDALException, ValueError, TypeError) as error:
        raise UnusableShape(f"Unreadable outline: {error}") from error
    if not shape.valid:
        repaired = _polygons(shape.make_valid())
        if abs(repaired.area - shape.area) > _REPAIR_TOLERANCE * abs(shape.area):
            raise UnusableShape(
                f"Invalid outline, and repairing it changes it: {shape.valid_reason}"
            )
        shape = repaired
    west, south, east, north = shape.extent if not shape.empty else (0, 0, 0, 0)
    if west < -180 or south < -90 or east > 180 or north > 90:
        clipped = _polygons(shape.intersection(WORLD))
        if shape.area - clipped.area > _REPAIR_TOLERANCE * shape.area:
            raise UnusableShape("The outline leaves the map.")
        shape = clipped
    if shape.empty or not shape.area:
        raise UnusableShape("The outline is empty.")
    return bytes(shape.wkb)


def _polygons(shape):
    """Only the surfaces: a repair can leave stray lines and points."""
    if isinstance(shape, Polygon | MultiPolygon):
        return shape
    parts = (
        [part for part in shape if isinstance(part, Polygon | MultiPolygon)] if len(shape) else []
    )
    flat = [p for part in parts for p in ([part] if isinstance(part, Polygon) else part)]
    return MultiPolygon(flat, srid=shape.srid)
