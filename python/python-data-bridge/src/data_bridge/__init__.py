"""Fetch published datasets, check them, and find out what changed since last time."""

from .changes import Changes, Fact, Rejection, compare, fingerprint
from .download import DownloadError, download
from .provider import DataProvider, Dataset
from .readers import read_geojson
from .remote import RemoteFile

__version__ = "0.1.0"

__all__ = [
    "Changes",
    "DataProvider",
    "Dataset",
    "DownloadError",
    "Fact",
    "Rejection",
    "RemoteFile",
    "compare",
    "download",
    "fingerprint",
    "read_geojson",
]
