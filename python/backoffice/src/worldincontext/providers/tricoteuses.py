"""The copy that Tricoteuses keeps of the open data of the National Assembly.

This volunteer group downloads the official files every day, and keeps the same documents in Git
repositories, one file for each. It serves when the site of the Assembly does not answer.
"""

import json
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from data_bridge import DownloadError

from .files import write_archive

SITE = "git.tricoteuses.fr"
_ADDRESS = f"https://{SITE}"
_TIMEOUT = 900  # Seconds, for the largest one on a slow line.


def copy_repository(name, folders, path):
    """Write the documents of a repository to ``path``, like the official archive has them.

    ``folders`` are those to read, with the name that the official archive gives to the documents
    of each. Returns the day of the latest change.
    """
    with tempfile.TemporaryDirectory() as folder:
        # Links are not followed: they could lead to any file of this computer.
        _git("clone", "--quiet", "--depth=1", "--config=core.symlinks=false",
             f"{_ADDRESS}/assemblee-opendata/{name}_opendata.git", folder)  # fmt: skip
        day = _git("-C", folder, "log", "-1", "--format=%cs").strip()
        files = {
            f"json/{kind}/{file.name}": (kind, file)
            for source, kind in folders.items()
            for file in sorted((Path(folder) / source).rglob("*.json"))
        }
        if not files:
            raise DownloadError(f"{SITE}: {name} has no document.")
        write_archive(_Documents(files), path)
    return date.fromisoformat(day)


class _Documents:
    """The documents, read one at a time. The official ones are each in an object of one key."""

    def __init__(self, files):
        self.files = files

    def items(self):
        for name, (kind, file) in self.files.items():
            yield name, json.dumps({kind: json.loads(file.read_bytes())}, ensure_ascii=False)


def _git(*arguments):
    # Never ask for a password: a repository that is gone must fail.
    options = {"env": {**os.environ, "GIT_TERMINAL_PROMPT": "0"}, "timeout": _TIMEOUT}
    try:
        return subprocess.run(
            ["git", *arguments], check=True, capture_output=True, text=True, **options
        ).stdout
    except subprocess.CalledProcessError as error:
        raise DownloadError(f"{SITE}: {error.stderr.strip()}") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DownloadError(f"{SITE}: {error}") from error
