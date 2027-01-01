"""What a source must say about itself, built on ProviderKit."""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from providerkit import Fallback, ProviderBase

from .download import DownloadError, download


@dataclass(frozen=True)
class Dataset:
    """One published version of a dataset, and the conditions for using it."""

    version: str
    url: str
    #: Expected SHA-256 of the file; empty to accept any content.
    sha256: str
    publisher: str
    license: str
    license_url: str
    #: The credit to show with the data.
    citation: str


class DataProvider(ProviderBase):
    """A source of data: where its file is, under which license, and how to read it.

    ``version``, ``url`` and ``sha256`` can be configured like any ProviderKit value, for
    instance to use a mirror. A configured URL drops the built-in checksum.
    """

    abstract = True
    unreachable_errors: tuple[type[Exception], ...] = (DownloadError,)
    config_prefix = "DATA_BRIDGE"
    config_keys = ["version", "url", "sha256"]
    provider_key = "key"
    _default_services_cfg = {
        "describe": {
            "label": "Describe",
            "description": "Version, license and address of the dataset",
            "format": "dict",
            "fields": {
                name: {"label": name, "description": name, "format": "str"}
                for name in Dataset.__dataclass_fields__
            },
        },
        "read": {
            "label": "Read",
            "description": "Records of a downloaded file",
            "format": "list",
            "fields": {},
        },
    }

    publisher = ""
    license = ""
    license_url = ""
    citation = ""
    dataset_version = ""
    dataset_url = ""
    dataset_sha256 = ""
    #: Environment variables without which the source refuses to answer, such as an access key.
    required_settings: tuple[str, ...] = ()

    def get_missing_settings(self) -> list[str]:
        """Those of ``required_settings`` that are empty: the source is then not worth asking."""
        return [name for name in self.required_settings if not os.environ.get(name, "").strip()]

    def describe(self) -> Dataset:
        url = self._get_config_or_env("url")
        sha256 = self._get_config_or_env("sha256")
        return Dataset(
            version=self._get_config_or_env("version") or self.dataset_version,
            url=url or self.dataset_url,
            sha256=sha256 or ("" if url else self.dataset_sha256),
            publisher=self.publisher,
            license=self.license,
            license_url=self.license_url,
            citation=self.citation,
        )

    def fetch(self, dataset: Dataset, path: Path, **query: Any) -> str:
        """Write the dataset to ``path`` and return its SHA-256.

        Override it for a source that is not one file, such as an API to query in several
        requests: write all the answers to ``path``, in an order that never changes. ``query``
        is what the caller wants from such a source.
        """
        return download(dataset.url, path, sha256=dataset.sha256)

    def check(self, dataset: Dataset, path: Path) -> None:
        """Raise ``InvalidFile`` if the file that was fetched cannot be the right one.

        What can be adapted is in ProviderKit: ``source_file_type`` and ``check_source_file()``.
        """
        # A provider with its own ``fetch()`` often writes something else than what it asks for.
        name = dataset.url if type(self).fetch is DataProvider.fetch else ""
        with path.open("rb") as file:
            self.check_source_file(file, name)

    def find_fallback(self, _service_name: str, *_args: Any, **_kwargs: Any) -> Fallback | None:
        """What replaces the source when ``fetch()`` cannot reach it, or None.

        Override it for a source that has another means, such as a mirror or an archive. It is
        called with ``"fetch"``, the dataset and the path: write the file there, and return its
        origin and the day when the source had this content.
        """
        return None

    def read(self, path: Path) -> Iterator[Any]:
        """Yield the records of the file, one at a time.

        Yield a ``Rejection`` for a record that cannot be used, rather than skipping it.
        """
        raise NotImplementedError
