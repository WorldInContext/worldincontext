"""Read parts of a large file on a server, without downloading it whole."""

import io
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pyarrow.parquet as pq
import requests
from data_bridge import DownloadError

_ATTEMPTS = 4
#: Parts of a file read at the same time.
_READERS = 8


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

    def readinto(self, buffer):
        """Used by ``io.BufferedReader``, to ask for large parts at a time."""
        content = self.read(len(buffer))
        buffer[: len(content)] = content
        return len(content)

    def close(self):
        self.session.close()
        super().close()


def tables_of(url, kept, columns, also=()):
    """The rows of a Parquet file that pass a test, in tables with these columns.

    ``kept`` receives a table that has the columns of ``also`` too.
    """
    with closing(RemoteFile(url)) as file, pq.ParquetFile(file) as table:
        metadata = table.metadata

    def read(group):
        with (
            closing(RemoteFile(url)) as file,
            pq.ParquetFile(file, metadata=metadata, pre_buffer=True) as table,
        ):
            rows = table.read_row_group(group, columns=[*columns, *also])
        return rows.filter(kept(rows)).select(columns)

    # Most of the time is spent waiting for the server.
    with ThreadPoolExecutor(_READERS) as readers:
        yield from readers.map(read, range(metadata.num_row_groups))
