"""Read the wanted rows of a large Parquet file on a server, without downloading it whole."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pyarrow.parquet as pq
from data_bridge import RemoteFile

#: Parts of a file read at the same time.
_READERS = 8


def tables_of(url, kept, columns, also=()):
    """The rows of a Parquet file that pass a test, in tables with these columns.

    ``kept`` receives a table that has the columns of ``also`` too.
    """
    with closing(RemoteFile(url, block=None)) as file, pq.ParquetFile(file) as table:
        metadata = table.metadata

    def read(group):
        with (
            closing(RemoteFile(url, block=None)) as file,
            pq.ParquetFile(file, metadata=metadata, pre_buffer=True) as table,
        ):
            rows = table.read_row_group(group, columns=[*columns, *also])
        return rows.filter(kept(rows)).select(columns)

    # Most of the time is spent waiting for the server.
    with ThreadPoolExecutor(_READERS) as readers:
        yield from readers.map(read, range(metadata.num_row_groups))
