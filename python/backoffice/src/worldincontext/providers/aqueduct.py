"""The flood maps of the World Resources Institute (Aqueduct Floods).

They give the depth of the water, for a flood of a chosen rarity, on cells of about 1 km that cover
the world. They ignore the dikes, and leave the usual bed of the rivers and the lakes out.
"""

import tempfile
import zipfile
from pathlib import Path

import numpy as np
import rasterio
from data_bridge import DataProvider
from rasterio.windows import Window

from .climate_portal import Layer
from .files import download_all

_FOLDER = "https://aqueduct.wridata.org/AqueductFloods20/"
_SHAPE = (21600, 43200)
#: Cells of the source, on each side, in a cell of a layer: 0.05 degree.
_BLOCK = 6
#: Lines read at once: the whole map takes 4 GB of memory.
_LINES = 40 * _BLOCK
#: Metres of water from which a place counts as flooded.
DEPTH = 0.1


class AqueductFloodsProvider(DataProvider):
    """``files`` are the names of the maps, by year."""

    name = "aqueduct_floods"
    display_name = "Aqueduct Floods Hazard Maps"
    publisher = "World Resources Institute"
    site_url = "https://www.wri.org/aqueduct"
    documentation_url = f"{_FOLDER}index.html"
    license = "Sans restriction d'usage ni de diffusion, en citant le WRI"
    license_url = "https://developers.google.com/earth-engine/datasets/catalog/WRI_Aqueduct_Flood_Hazard_Maps_V2"
    dataset_url = _FOLDER
    dataset_version = "2020-10-20"
    citation = (
        "Aqueduct Floods Hazard Maps, version 2, World Resources Institute ; méthode : Ward et "
        "al. 2020, Aqueduct Floods Methodology"
    )

    def __init__(self, code, files):
        super().__init__(name=f"{self.name}_{code}")
        self.files = files

    def fetch(self, dataset, path):
        urls = {f"{year}.tif": f"{_FOLDER}{name}.tif" for year, name in self.files.items()}
        return download_all(urls, path)

    def read(self, path):
        """For each year, the share of the land that is flooded, in percent."""
        with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory() as folder:
            for name in sorted(archive.namelist()):
                with rasterio.open(archive.extract(name, folder)) as file:
                    shares = _shares(file)
                year = int(name.removesuffix(".tif"))
                yield Layer(year, year, shares)
                Path(folder, name).unlink()


def _shares(file):
    if file.shape != _SHAPE:
        raise ValueError(f"The grid has changed: {file.shape} instead of {_SHAPE}")
    lines = []
    for line in range(0, file.height, _LINES):
        depth = file.read(1, window=Window(0, line, file.width, _LINES))
        land = _count(depth != file.nodata)
        lines.append(np.ma.masked_array(100 * _count(depth >= DEPTH), land == 0, dtype="f4"))
        lines[-1] /= np.maximum(land, 1)
    # From the north in the source, from the south in a layer.
    return np.ma.concatenate(lines)[::-1]


def _count(cells):
    """How many are true in each block."""
    height, width = cells.shape
    blocks = cells.reshape(height // _BLOCK, _BLOCK, width // _BLOCK, _BLOCK)
    return blocks.sum(axis=(1, 3))
