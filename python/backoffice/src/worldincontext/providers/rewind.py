"""Go back in time from the outlines of today, one change after the other."""

from collections import defaultdict

from django.contrib.gis.geos import (
    GeometryCollection,
    GEOSException,
    MultiPolygon,
    Polygon,
)

#: As a share of the coordinates: about a centimetre.
_OVERLAP = 1e-9


class Rewind:
    """The outlines on a day that moves towards the past, and what they were until then."""

    def __init__(self, outlines):
        #: Outlines on the day reached so far.
        self.now = dict(outlines)
        self._until = dict.fromkeys(self.now)
        #: For each division, its (first day, day after the last one or None, outline), from the
        #: latest to the oldest.
        self.history = defaultdict(list)

    def before(self, day, key, outline):
        """The division had this ``outline`` before ``day``, or did not exist if None."""
        if key in self.now:
            end, later = self._until.pop(key), self.now.pop(key)
            if end != day:  # Two changes can happen on the same day.
                self.history[key].append((day, end, later))
        if outline is not None:
            self.now[key], self._until[key] = outline, day

    def stop(self, day):
        """Nothing is known before ``day``. Return the history."""
        for key in list(self.now):
            self.before(day, key, None)
        return self.history


def take_away(whole, land, crumb, near):
    """``whole`` without ``land``, and ``land`` with the crumbs left between both.

    Two sources do not draw the same limit in the same way: a part of ``whole`` smaller than
    ``crumb`` and closer to ``land`` than ``near`` is only a difference between them.
    """
    parts = polygons(whole.difference(land))
    crumbs = [part for part in parts if part.area < crumb and part.distance(land) < near]
    left = MultiPolygon([part for part in parts if part not in crumbs], srid=whole.srid)
    return left, unite([land, *crumbs])


def unite(shapes):
    shapes = list(shapes)
    srid = shapes[0].srid if shapes else 4326
    try:
        return GeometryCollection(*shapes, srid=srid).unary_union
    except GEOSException:
        # The limits nearly coincide, but not quite: let them overlap a little.
        width = max(map(abs, shapes[0].extent)) * _OVERLAP
        larger = (shape.buffer_with_style(width, quadsegs=1, join_style=2) for shape in shapes)
        return GeometryCollection(*larger, srid=srid).unary_union


def polygons(shape):
    if isinstance(shape, Polygon):
        return [shape]
    return [part for part in shape if isinstance(part, Polygon)]
