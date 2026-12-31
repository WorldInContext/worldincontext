"""Sources that publish their figures in several files."""

import hashlib
import tempfile
import time
import zipfile
import zlib
from functools import partial
from pathlib import Path

import data_bridge

#: Some sites cut the transfer of a large file that nobody asked for lately, until their cache has
#: the whole file. That takes a few minutes at most.
download = partial(data_bridge.download, attempts=10)

#: How many times a file is asked for, at most, to a site that needs pauses.
_ATTEMPTS = 5
_NO_DATE = (1980, 1, 1, 0, 0, 0)


def download_all(
    urls, path, *, compress=False, texts=(), pause=0, former=None, fresh=(), user_agent=""
):
    """Write the files of ``urls``, by name, to one archive and return its SHA-256.

    The archive only depends on the files: the same ones always give the same SHA-256. Compress
    long texts: the archive is kept. ``texts`` are other contents to add, by name.
    ``pause`` is a number of seconds to wait between two files, for a site that needs it.
    The files that ``former`` has, a ``FormerFiles``, are copied instead of being asked again,
    except those named in ``fresh``. It keeps the new ones, in case the import is interrupted.
    ``user_agent`` is our name, for a site that asks for it.
    """
    method = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(path, "w") as archive:
        file = Path(folder) / "file"
        known = set(former.namelist()).difference(fresh) if former else ()
        asked = False
        for name, url in data_bridge.track(urls.items(), len(urls)):
            if name in known:
                archive.writestr(zipfile.ZipInfo(name, _NO_DATE), former.read(name), method)
                continue
            _download_gently(url, file, pause, user_agent, has_answered=asked)
            asked = True
            content = file.read_bytes()
            if former is not None:
                former.keep(name, content)
            archive.writestr(zipfile.ZipInfo(name, _NO_DATE), content, method)
        for name, text in dict(texts).items():
            archive.writestr(zipfile.ZipInfo(name, _NO_DATE), text, method)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _download_gently(url, file, pause, user_agent="", *, has_answered=False):
    """After too many requests, some sites refuse the next ones or answer with an empty file.

    With a ``pause``, wait longer and longer before asking again. A site that refuses the very
    first request, unlike one that ``has_answered``, will not change its mind in a few minutes.
    """
    named = {"user_agent": user_agent} if user_agent else {}
    for attempt in range(1, _ATTEMPTS + 1):
        time.sleep(pause)
        try:
            download(url, file, **named)
            if file.stat().st_size:
                return
            raise data_bridge.DownloadError(f"{url}: the file is empty.")
        except data_bridge.DownloadError as error:
            is_final = isinstance(error, data_bridge.SourceRefused) and not has_answered
            if not pause or is_final or attempt == _ATTEMPTS:
                raise
        time.sleep(20 * attempt)


def copy_members(archive, path, is_wanted):
    """Write the documents of ``archive`` whose name is wanted to another one, by name.

    As above, the new archive only depends on the documents.
    """
    members = [member for member in archive.infolist() if is_wanted(member.filename)]
    contents = {}
    for member in sorted(members, key=lambda member: member.header_offset):  # Forwards only.
        contents[member.filename] = zlib.compress(archive.read(member))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as copy:
        for name in sorted(contents):
            document = zlib.decompress(contents.pop(name))
            copy.writestr(zipfile.ZipInfo(name, _NO_DATE), document, zipfile.ZIP_DEFLATED)


def write_archive(members, path):
    """Write texts, by name, to a compressed archive that only depends on them."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            info = zipfile.ZipInfo(name, _NO_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download_text(url, *, pause=0):
    """The content of a page, such as a list of files. ``pause`` is the same as above."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "page"
        _download_gently(url, file, pause)
        return file.read_text(encoding="utf-8", errors="replace")
