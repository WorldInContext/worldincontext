"""Read large files without loading them whole."""

import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import ijson


@contextmanager
def _opened(path):
    """The file itself, or the only file of a ZIP archive."""
    if not zipfile.is_zipfile(path):
        with path.open("rb") as file:
            yield file
        return
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if not name.endswith("/")]
        if len(members) != 1:
            raise ValueError(f"Expected one file in the archive, found {len(members)}.")
        with archive.open(members[0]) as file:
            yield file


def read_geojson(path: Path) -> Iterator[dict]:
    """Yield the features of a GeoJSON ``FeatureCollection``, zipped or not."""
    with _opened(path) as file:
        yield from ijson.items(file, "features.item", use_float=True)
