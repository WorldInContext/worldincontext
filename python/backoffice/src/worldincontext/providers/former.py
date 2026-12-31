"""For the sources with many files: only ask for those that are not here yet."""

import shutil
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, unquote

from django.conf import settings
from django_data_bridge.engine import latest_file


class FormerFiles:
    """The files of the last archive, and those that an interrupted import already received.

    The latter are in ``folder``, one by one, until the import succeeds: hours of download are
    not lost when the site closes or the worker stops.
    """

    def __init__(self, folder, archive=None):
        self.folder, self.archive = Path(folder), archive
        self.received = set()
        if self.folder.is_dir():
            # The others were being written when the import stopped.
            self.received = {unquote(one.stem) for one in self.folder.glob("*.z")}

    def __bool__(self):
        return bool(self.namelist())

    def namelist(self):
        known = self.archive.namelist() if self.archive else []
        return [*known, *sorted(self.received.difference(known))]

    def read(self, name):
        if name in self.received:
            return zlib.decompress(self._path(name).read_bytes())
        if self.archive is None:
            raise KeyError(name)
        return self.archive.read(name)

    def keep(self, name, content):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(name)
        partial = path.with_suffix(".partial")
        partial.write_bytes(zlib.compress(content))
        partial.replace(path)
        self.received.add(name)

    def forget(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        self.received = set()

    def _path(self, name):
        return self.folder / f"{quote(name, safe='')}.z"


@contextmanager
def _opened(snapshot):
    """The archive of a snapshot, or None. A copy added by hand can be anything."""
    if snapshot is None:
        yield None
        return
    with snapshot.file.open("rb") as file:
        if not zipfile.is_zipfile(file):
            yield None
            return
        with zipfile.ZipFile(file) as archive:
            yield archive


def fetch_the_rest(provider, dataset, path):
    """Call ``provider.fetch()`` with the files that are already here."""
    folder = Path(settings.MEDIA_ROOT) / "data-bridge-received" / provider.name
    with _opened(latest_file(provider)) as archive:
        former = FormerFiles(folder, archive)
        sha256 = provider.fetch(dataset, path, former)
    former.forget()
    return sha256
