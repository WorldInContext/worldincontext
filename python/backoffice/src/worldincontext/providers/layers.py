"""Read the zipped shapefiles and GeoPackages that administrations publish."""

import tempfile
import zipfile
from contextlib import contextmanager

from django.contrib.gis.gdal import DataSource
from django.contrib.gis.geos import GEOSGeometry


@contextmanager
def zipped_layer(archive, member, layer=0, archived_in=None):
    """The features of the file ``member`` of ``archive``, usable inside the ``with`` block.

    ``archived_in`` is the archive that holds the file, when ``archive`` is made of archives.
    """
    with tempfile.TemporaryDirectory() as folder:
        with zipfile.ZipFile(archive) as files:
            # All of them: a shapefile is made of several files.
            files.extractall(folder)
        if archived_in:
            with zipfile.ZipFile(f"{folder}/{archived_in}") as files:
                files.extractall(folder)
        yield DataSource(f"{folder}/{member}")[layer]


def surface(feature):
    """The outline of a feature, without the heights and measures that some files add."""
    geometry = feature.geom
    geometry.set_3d(False)
    geometry.set_measured(False)
    return GEOSGeometry(memoryview(geometry.wkb), srid=geometry.srid)
