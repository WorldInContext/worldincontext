"""Read parts of a large file on a server, without downloading it whole."""

import io

import requests
from data_bridge import DownloadError

_ATTEMPTS = 4


class RemoteFile(io.RawIOBase):
    """A file that is read where it is, with HTTP range requests."""

    def __init__(self, url):
        self.url = url
        self.session = requests.Session()
        self.position = 0
        answer = self._ask({"Range": "bytes=0-0"})
        self.size = int(answer.headers["Content-Range"].rpartition("/")[2])

    def _ask(self, headers):
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                answer = self.session.get(self.url, headers=headers, timeout=60)
                if answer.status_code == 206:
                    return answer
                reason = f"HTTP {answer.status_code} instead of a part of the file"
            except requests.RequestException as error:
                reason = error
            if attempt == _ATTEMPTS:
                raise DownloadError(f"{self.url}: {reason}")

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        origin = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = origin + offset
        return self.position

    def read(self, size=-1):
        end = self.size if size < 0 else min(self.position + size, self.size)
        if end <= self.position:
            return b""
        answer = self._ask({"Range": f"bytes={self.position}-{end - 1}"})
        self.position += len(answer.content)
        return answer.content

    def close(self):
        self.session.close()
        super().close()
