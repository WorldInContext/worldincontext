"""The mean, over the land of a territory, of figures given for the cells of a grid."""

import math
from dataclasses import dataclass

import numpy as np
import shapely


@dataclass(frozen=True)
class Grid:
    """Cells of ``step`` degrees. The centre of the first one is at ``south`` and ``west``."""

    step: float
    south: float
    west: float
    rows: int
    columns: int

    def cut(self, geometry):
        """The part of ``geometry`` in each cell that it touches: row, column and shape.

        The shape is None if it fills the cell. The geometry is cut in two again and again: far
        faster, for a large country, than comparing its whole outline with each cell.
        """
        bounds = shapely.bounds(geometry)
        if math.isnan(bounds[0]):
            return
        left, bottom, right, top = bounds
        rows = self._cells(bottom, top, self.south)
        columns = self._cells(left, right, self.west)
        waiting = [(geometry, *rows, *columns)]
        while waiting:
            shape, first_row, last_row, first_column, last_column = waiting.pop()
            if shape.is_empty:
                continue
            height, width = last_row - first_row, last_column - first_column
            if shape.area > height * width * self.step**2 * (1 - 1e-9):
                for row in range(first_row, last_row):
                    for column in range(first_column, last_column):
                        yield row, column % self.columns, None
                continue
            if height == width == 1:
                # The first column is on both sides of the 180th meridian.
                yield first_row, first_column % self.columns, shape
                continue
            if height > width:
                middle = first_row + height // 2
                parts = (
                    (first_row, middle, first_column, last_column),
                    (middle, last_row, first_column, last_column),
                )
            else:
                middle = first_column + width // 2
                parts = (
                    (first_row, last_row, first_column, middle),
                    (first_row, last_row, middle, last_column),
                )
            for part in parts:
                waiting.append((shapely.clip_by_rect(shape, *self.box(*part)), *part))

    def weigh(self, pieces):
        """The cells of ``pieces`` and the surface in each, to give to ``mean``."""
        found = {}
        for row, column, shape in pieces:
            if area := self.step**2 if shape is None else shape.area:
                cell = row * self.columns + column
                # A degree of longitude is shorter far from the equator.
                latitude = math.radians(self.south + row * self.step)
                found[cell] = found.get(cell, 0) + area * max(math.cos(latitude), 1e-6)
        return np.array(list(found), dtype=int), np.array(list(found.values()))

    def _cells(self, start, end, origin):
        """The first cell, and the one after the last."""
        first = math.floor((start - origin) / self.step + 0.5)
        return first, max(first + 1, math.ceil((end - origin) / self.step + 0.5))

    def box(self, first_row, last_row, first_column, last_column):
        """The edges of a block of cells: west, south, east and north."""
        return (
            self.west + (first_column - 0.5) * self.step,
            self.south + (first_row - 0.5) * self.step,
            self.west + (last_column - 0.5) * self.step,
            self.south + (last_row - 0.5) * self.step,
        )


def mean(values, weights):
    """The mean of each layer of ``values`` (layer, cell), masked if half the surface has none."""
    known = ~np.ma.getmaskarray(values)
    surface = known @ weights
    total = np.ma.filled(values, 0) @ weights
    enough = surface * 2 > weights.sum()
    return np.ma.masked_array(np.divide(total, surface, where=enough, out=total * 0), ~enough)


#: That of ERA5 and CMIP6, that of the sea levels of the IPCC, and that of the floods.
QUARTER_DEGREE = Grid(0.25, -90, -180, 721, 1440)
ONE_DEGREE = Grid(1, -89.5, -179.5, 180, 360)
TWENTIETH_DEGREE = Grid(0.05, -89.975, -179.975, 3600, 7200)
