"""The sea along the coast of a territory."""

import json

import shapely
import shapely.geometry

from .grid import ONE_DEGREE

#: How far from its coast, in degrees, the sea counts for a territory: about 10 km. The oceans are
#: drawn more roughly than the territories, so that both do not touch exactly.
NEAR = 0.1
#: Its level does not follow that of the oceans.
_CASPIAN = shapely.Point(50.5, 42)


class Ocean:
    """The oceans, cut along the grid of the sea levels."""

    def __init__(self, geojson):
        outlines = [feature["geometry"] for feature in json.loads(geojson)["features"]]
        seas = shapely.get_parts([shapely.geometry.shape(outline) for outline in outlines])
        parts = {}
        for sea in seas:
            if sea.contains(_CASPIAN):
                continue
            for row, column, piece in ONE_DEGREE.cut(sea):
                if piece is None:
                    piece = shapely.box(*ONE_DEGREE.box(row, row + 1, column, column + 1))
                parts.setdefault((row, column), []).append(piece)
        self.parts = {cell: shapely.union_all(pieces) for cell, pieces in parts.items()}
        self.index = shapely.STRtree(list(self.parts.values()))

    def along(self, outline):
        """The pieces of sea near ``outline``: row, column and shape. None for an inland place."""
        if not len(self.index.query(outline, predicate="dwithin", distance=NEAR)):
            return
        for row, column, piece in ONE_DEGREE.cut(outline.buffer(NEAR)):
            if sea := self.parts.get((row, column)):
                yield row, column, sea if piece is None else piece.intersection(sea)
