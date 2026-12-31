"""Fetch published datasets, check them, and find out what changed since last time."""

from .changes import Changes, Fact, Rejection, compare, fingerprint
from .download import DownloadError, SourceRefused, SourceUnavailable, download, find_cause
from .progress import listen, report, track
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
    "SourceRefused",
    "SourceUnavailable",
    "compare",
    "download",
    "find_cause",
    "fingerprint",
    "listen",
    "read_geojson",
    "report",
    "track",
]
