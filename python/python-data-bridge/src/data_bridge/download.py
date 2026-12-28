"""Download a file with limits, retries and a checksum."""

import hashlib
import time
from pathlib import Path

import requests
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

_CHUNK = 1 << 20
_FAILURES = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)


class DownloadError(Exception):
    """The file could not be fetched, or is not the expected one."""


def download(
    url: str,
    path: Path,
    *,
    sha256: str = "",
    max_bytes: int = 1 << 30,
    attempts: int = 3,
    timeout: float = 60,
    accept: str = "*/*",
) -> str:
    """Write ``url`` to ``path`` and return its SHA-256.

    ``accept`` is the media type to ask for, for the services that need one.

    Network failures and server errors are retried with a growing delay, and rate limits as
    the server asks. Any other refusal is final.
    """
    for attempt in range(1, attempts + 1):
        try:
            found = _fetch(url, path, max_bytes, timeout, accept)
            break
        except (*_FAILURES, _ServerError) as error:
            if attempt == attempts:
                raise DownloadError(f"{url}: {error}") from error
            time.sleep(2**attempt)
        except (requests.RequestException, RateLimitError) as error:
            raise DownloadError(f"{url}: {error}") from error
    if sha256 and found != sha256.lower():
        raise DownloadError(f"{url}: expected SHA-256 {sha256}, found {found}.")
    return found


class _ServerError(Exception):
    pass


def _fetch(url, path, max_bytes, timeout, accept):
    digest, size = hashlib.sha256(), 0
    response = call_with_rate_limit(
        lambda: requests.get(url, stream=True, timeout=timeout, headers={"Accept": accept}),
        default_wait=5,
    )
    with response:
        if response.status_code >= 500:
            raise _ServerError(f"HTTP {response.status_code}")
        response.raise_for_status()
        with path.open("wb") as file:
            for chunk in response.iter_content(_CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise DownloadError(f"{url}: larger than {max_bytes} bytes.")
                digest.update(chunk)
                file.write(chunk)
    return digest.hexdigest()
