"""Draw limits with fewer points, without opening gaps between neighbours."""

from django.contrib.gis.geos import LineString, MultiPolygon, Polygon


def simplify_together(surfaces, tolerance):
    """The same surfaces, whose limits may move by ``tolerance``, in the unit of their points.

    Simplifying each surface alone would draw the limit that two of them share in two ways. Here,
    each stretch of limit between two junctions is simplified once, for all the surfaces along it.
    Neighbours must share their points, as they do in the files of the administrations.
    """
    surfaces = list(surfaces)
    outlines = [
        [[ring.coords[:-1] for ring in polygon] for polygon in _polygons(surface)]
        for surface in surfaces
    ]
    rings = [ring for outline in outlines for polygon in outline for ring in polygon]
    junctions = _junctions(rings)
    known = {}
    for surface, outline in zip(surfaces, outlines, strict=True):
        polygons = []
        for polygon in outline:
            exterior, *holes = (_simplify(ring, junctions, tolerance, known) for ring in polygon)
            if exterior:
                polygons.append(Polygon(exterior, *filter(None, holes)))
        simplified = MultiPolygon(polygons, srid=surface.srid)
        if not simplified.valid:
            simplified = simplified.buffer(0)
        yield surface if simplified.empty else simplified


def _polygons(surface):
    return [surface] if isinstance(surface, Polygon) else list(surface)


def _junctions(rings):
    """The points where more than two stretches of limit meet."""
    neighbours = {}
    for ring in rings:
        for before, point, after in zip(
            [ring[-1], *ring], ring, [*ring[1:], ring[0]], strict=False
        ):
            neighbours.setdefault(point, set()).update((before, after))
    return {point for point, around in neighbours.items() if len(around) > 2}


def _simplify(ring, junctions, tolerance, known):
    """The closed ring, or None if it is too thin to be drawn."""
    ends = sorted(point for point in ring if point in junctions)
    if len(ends) < 2:
        # Nothing to hold on to: take two points that do not depend on where the ring starts.
        first = ends[0] if ends else min(ring)
        ends = [first, max(ring, key=lambda point: (_distance(point, first), point))]
    start = ring.index(ends[0])
    ends = set(ends)
    simplified, stretch = [], []
    for point in [*ring[start:], *ring[: start + 1]]:
        stretch.append(point)
        if point in ends and len(stretch) > 1:
            simplified += _stretch(tuple(stretch), tolerance, known)[:-1]
            stretch = [point]
    return [*simplified, simplified[0]] if len(simplified) > 2 else None


def _stretch(points, tolerance, known):
    backwards = points[::-1]
    if backwards < points:
        return _stretch(backwards, tolerance, known)[::-1]
    if points not in known:
        known[points] = LineString(points).simplify(tolerance).coords
    return known[points]


def _distance(one, other):
    return (one[0] - other[0]) ** 2 + (one[1] - other[1]) ** 2
