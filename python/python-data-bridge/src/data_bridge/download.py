"""Download a file with limits, retries and a checksum."""

import hashlib
import html
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

_CHUNK = 1 << 16
_LONGEST_WAIT = 30
_FAILURES = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)


class DownloadError(Exception):
    """The file could not be fetched, or is not the expected one."""


class SourceUnavailable(DownloadError):
    """The source does not work for now: no answer, an error of its own, or maintenance."""


class SourceRefused(DownloadError):
    """The source works, but does not let us read it."""


_REFUSALS = (401, 403, 407, 451)
#: What the address of a file ends with when a web page cannot be the right answer.
_DATA = re.compile(r"\.(csv|geojson|gpkg|gz|json|nc|parquet|pdf|tiff?|tsv|xlsx?|xml|zip)$", re.I)
_PAGE = re.compile(rb"\s*(<!--.*?-->\s*)*<(!doctype\s+html|html)\b", re.I | re.S)
_TITLE = re.compile(rb"<title[^>]*>(.*?)</title>", re.I | re.S)


def find_cause(error: BaseException | None) -> type[DownloadError] | None:
    """``SourceUnavailable`` or ``SourceRefused`` if that is why it failed, or None.

    It also looks at the errors that led to this one: a provider can ask with its own client.
    """
    while error is not None:
        if isinstance(error, (SourceUnavailable, SourceRefused)):
            return type(error)
        if isinstance(error, (*_FAILURES, RateLimitError)):
            return SourceUnavailable
        response = getattr(error, "response", None)
        if (status := getattr(response, "status_code", None)) is not None:
            if status in _REFUSALS:
                return SourceRefused
            if status >= 500 or status == 429:
                return SourceUnavailable
        error = error.__cause__
    return None


def download(
    url: str,
    path: Path,
    *,
    sha256: str = "",
    max_bytes: int = 1 << 30,
    attempts: int = 3,
    timeout: float = 60,
    accept: str = "*/*",
    user_agent: str = "",
) -> str:
    """Write ``url`` to ``path`` and return its SHA-256.

    ``accept`` is the media type to ask for, for the services that need one.
    ``user_agent`` is the name of the client, for those that refuse the default one.

    Network failures and server errors are retried with a growing delay, and rate limits as
    the server asks. Any other refusal is final. A transfer that was cut goes on from where it
    stopped if the server allows it, and only the ``attempts`` that bring nothing count.

    A web page is not accepted in place of a file of data: sites in maintenance often send one.
    """
    transfer, attempt = _Transfer(path, max_bytes), 1
    while True:
        received = transfer.size
        try:
            transfer.run(url, timeout, accept, user_agent)
            break
        except (*_FAILURES, _ServerError, RateLimitError) as error:
            # Some servers say to come back in 0 seconds, then refuse again: they need a pause.
            if isinstance(error, RateLimitError) and error.retry_after != 0:
                raise SourceUnavailable(f"{url}: {error}") from error
            attempt = 1 if transfer.size > received else attempt + 1
            if attempt > attempts:
                raise SourceUnavailable(f"{url}: {error}") from error
            time.sleep(min(2**attempt, _LONGEST_WAIT))
        except requests.RequestException as error:
            raise (find_cause(error) or DownloadError)(f"{url}: {error}") from error
    if _DATA.search(urlsplit(url).path) and (page := _read_page(path)) is not None:
        title = f" titled “{page}”" if page else ""
        raise SourceUnavailable(f"{url}: a web page{title} came instead of the file.")
    found = transfer.digest.hexdigest()
    if sha256 and found != sha256.lower():
        raise DownloadError(f"{url}: expected SHA-256 {sha256}, found {found}.")
    return found


def _read_page(path):
    """The title of a web page, or None for any other file."""
    with path.open("rb") as file:
        start = file.read(1 << 14)
    if not _PAGE.match(start.removeprefix(b"\xef\xbb\xbf")):
        return None
    title = _TITLE.search(start)
    return " ".join(html.unescape(title[1].decode(errors="replace")).split()) if title else ""


class _ServerError(Exception):
    pass


class _Transfer:
    """What was received of a file, over one or several requests."""

    def __init__(self, path, max_bytes):
        self.path, self.max_bytes = path, max_bytes
        self._restart()

    def _restart(self):
        self.digest, self.size = hashlib.sha256(), 0
        #: Tells the server which version of the file the received part comes from.
        self.validator = None

    def run(self, url, timeout, accept, user_agent):
        headers = {"Accept": accept}
        if user_agent:
            headers["User-Agent"] = user_agent
        if self.size and self.validator:
            headers |= {"Range": f"bytes={self.size}-", "If-Range": self.validator}
        response = call_with_rate_limit(
            lambda: requests.get(url, headers=headers, stream=True, timeout=timeout),
            default_wait=5,
        )
        with response:
            if response.status_code >= 500:
                raise _ServerError(f"HTTP {response.status_code}")
            response.raise_for_status()
            part = response.headers.get("Content-Range", "")
            if response.status_code != 206 or not part.startswith(f"bytes {self.size}-"):
                self._restart()
                self.validator = _get_validator(response)
            with self.path.open("ab" if self.size else "wb") as file:
                for chunk in response.iter_content(_CHUNK):
                    self.size += len(chunk)
                    if self.size > self.max_bytes:
                        raise DownloadError(f"{url}: larger than {self.max_bytes} bytes.")
                    self.digest.update(chunk)
                    file.write(chunk)


def _get_validator(response):
    """A compressed answer cannot be resumed: its positions are not those of the file."""
    if response.headers.get("Content-Encoding"):
        return None
    tag = response.headers.get("ETag", "")
    return tag if tag.startswith('"') else response.headers.get("Last-Modified")
