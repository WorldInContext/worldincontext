"""Read a part of a large file without downloading the rest."""

import io
import time

import requests
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from .download import _FAILURES, _LONGEST_WAIT, DownloadError, _get_validator, _ServerError


class RemoteFile(io.RawIOBase):
    """A file on a server, read by blocks as they are needed: ``zipfile`` can open it.

    Only the last block is kept, so read forwards whenever possible. The server must answer range
    requests. If the file changes meanwhile, reading fails: parts of two versions never mix.
    """

    def __init__(self, url, *, block=1 << 20, attempts=5, timeout=60):
        super().__init__()
        self.url, self.block, self.attempts, self.timeout = url, block, attempts, timeout
        #: Its cookies lead to the same server each time: the others may name versions otherwise.
        self.session = requests.Session()
        self.position = 0
        #: Number and content of the last block.
        self.number, self.content = None, b""
        self.size = self.validator = None
        self._load(0)

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = max(start + offset, 0)
        return self.position

    def readinto(self, buffer):
        if self.position >= self.size:
            return 0
        number, start = divmod(self.position, self.block)
        self._load(number)
        part = self.content[start : start + len(buffer)]
        buffer[: len(part)] = part
        self.position += len(part)
        return len(part)

    def _load(self, number):
        if number == self.number:
            return
        for attempt in range(1, self.attempts + 1):
            try:
                self.content, self.number = self._request(number * self.block), number
                return
            except (*_FAILURES, _ServerError) as error:
                if attempt == self.attempts:
                    raise DownloadError(f"{self.url}: {error}") from error
                time.sleep(min(2**attempt, _LONGEST_WAIT))
            except (requests.RequestException, RateLimitError) as error:
                raise DownloadError(f"{self.url}: {error}") from error

    def _request(self, start):
        headers = {
            "Range": f"bytes={start}-{start + self.block - 1}",
            "Accept-Encoding": "identity",
        }
        if self.validator:
            headers["If-Range"] = self.validator
        response = call_with_rate_limit(
            lambda: self.session.get(self.url, headers=headers, stream=True, timeout=self.timeout),
            default_wait=5,
        )
        with response:
            if response.status_code >= 500:
                raise _ServerError(f"HTTP {response.status_code}")
            response.raise_for_status()
            part = response.headers.get("Content-Range", "")
            if response.status_code != 206 or not part.startswith(f"bytes {start}-"):
                reason = "changed while it was read" if self.size else "cannot be read by parts"
                raise DownloadError(f"{self.url}: {reason}.")
            self.size = int(part.rpartition("/")[2])
            self.validator = _get_validator(response)
            content = response.content
        if len(content) != min(self.block, self.size - start):
            raise _ServerError("Incomplete answer.")
        return content
