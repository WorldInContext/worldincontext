"""Sources that publish their figures in several files."""

import hashlib
import tempfile
import zipfile
from pathlib import Path

from data_bridge import download

_NO_DATE = (1980, 1, 1, 0, 0, 0)


def download_all(urls, path):
    """Write the files of ``urls``, by name, to one archive and return its SHA-256.

    The archive only depends on the files: the same ones always give the same SHA-256.
    """
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(path, "w") as archive:
        file = Path(folder) / "file"
        for name, url in urls.items():
            download(url, file)
            archive.writestr(zipfile.ZipInfo(name, _NO_DATE), file.read_bytes())
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_archive(members, path):
    """Write texts, by name, to a compressed archive that only depends on them."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            info = zipfile.ZipInfo(name, _NO_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download_text(url):
    """The content of a page, such as a list of files."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "page"
        download(url, file)
        return file.read_text(encoding="utf-8", errors="replace")
