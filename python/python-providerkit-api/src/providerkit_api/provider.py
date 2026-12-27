"""A ProviderKit provider whose behaviour is its configuration."""

import hashlib
import time
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit

from providerkit import ProviderBase

from .client import ApiError, Client, public_address
from .description import Description
from .records import (
    Problem,
    ReadError,
    Record,
    find_records,
    list_paths,
    look_up,
    map_record,
    parse,
)

MAX_PAGES = 5000
_NO_DATE = (1980, 1, 1, 0, 0, 0)


@dataclass(frozen=True)
class Trial:
    """What the first answer gives."""

    #: Some records taken at regular intervals, or what is wrong with them.
    items: list[Record | Problem]
    #: How many records the first answer has.
    found: int
    skipped: int
    #: Paths of the first record, with their values.
    paths: list[tuple[str, str]]


class ApiProvider(ProviderBase):
    """Calls the API that ``config`` describes. See ``Description`` for its entries.

    ProviderKit can load it from a JSON file, like any other provider. The key is given apart, in
    ``secret``: it is never read from ``config``, so that a description can be shown and shared.
    """

    name = "api"
    display_name = "Web API"
    description = "A web API described with data"
    provider_key = "key"
    config_keys = [item.name for item in fields(Description)]
    _default_services_cfg = {
        "sample": {
            "label": "Sample",
            "description": "Some records of the first answer, with their fields",
            "format": "list",
            "fields": {},
        },
    }
    secret = ""  # nosec B105
    #: Hosts that may be private, or without https.
    trusted_hosts: frozenset[str] = frozenset()

    def describe_api(self) -> Description:
        # Only what was given to this provider: environment variables have no say, because
        # whoever chooses the name of the provider would choose which ones are sent.
        return Description.load(self.config)

    @property
    def address(self) -> str:
        """The address with its parameters, without the key."""
        api = self.describe_api()
        if not api.params:
            return api.url
        return f"{api.url}{'&' if urlsplit(api.url).query else '?'}{urlencode(api.params)}"

    def _client(self, api, **options):
        return Client(
            api.auth, self.secret, api.headers, trusted_hosts=self.trusted_hosts, **options
        )

    def fetch(self, path: Path) -> str:
        """Write the answers to ``path`` and return its SHA-256.

        It is the answer itself, or an archive of the answers of an API with pages. The same
        answers always give the same file.
        """
        api = self.describe_api()
        with self._client(api) as client:
            if api.pagination.kind == "none":
                path.write_bytes(_ask(client, api.url, api.params))
            else:
                with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                    for number, (content, _) in enumerate(_pages(client, api), 1):
                        entry = zipfile.ZipInfo(f"{number:05}.{api.format}", _NO_DATE)
                        entry.compress_type = zipfile.ZIP_DEFLATED
                        archive.writestr(entry, content)
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def read(self, path: Path) -> Iterator[Record | Problem]:
        """The records of a file written by ``fetch``, without those that the rules skip."""
        api = self.describe_api()
        number = 0
        for content in _contents(api, path):
            for raw in find_records(parse(content, api), api.records):
                number += 1
                item = map_record(api, raw, number)
                if item is not None:
                    yield item
        if not number:
            raise ReadError(f"The answer has no record at '{api.records}'.")

    def try_out(self, limit: int = 10) -> Trial:
        """Ask for the first answer only, quickly, and show what it gives."""
        api = self.describe_api()
        with self._client(api, attempts=1, max_wait=0, timeout=20, max_duration=30) as client:
            if api.pagination.kind == "none":
                document = parse(_ask(client, api.url, api.params), api)
            else:
                _, document = next(_pages(client, api))
            raws = find_records(document, api.records)
            if not raws:
                raise ReadError(
                    f"The answer has no record at '{api.records}'. It holds: {_outline(document)}"
                )
        items, skipped = [], 0
        for number, raw in enumerate(raws, 1):
            item = map_record(api, raw, number)
            if item is None:
                skipped += 1
            else:
                items.append(item)
        # The first records often look alike: one country, or groups of countries.
        if len(items) > limit:
            items = [items[len(items) * number // limit] for number in range(limit)]
        return Trial(items, len(raws), skipped, list_paths(raws[0]))

    def sample(self, limit: int = 10) -> list[dict[str, Any]]:
        """ProviderKit service: some records of the first answer, as dictionaries."""
        return [dict(item.values) for item in self.try_out(limit).items if type(item) is Record]


def _ask(client, url, params, *, may_end=False):
    """The content of the answer, or None if there is nothing there and ``may_end``."""
    answer = client.get(url, params)
    if may_end and answer.status == 404:
        return None
    if answer.status >= 400:
        start = client.clean(answer.content[:300].decode("utf-8", "replace")).strip()
        raise ApiError(f"{public_address(url)}: HTTP {answer.status}. {start}")
    return answer.content


def _pages(client, api) -> Iterator[tuple[bytes, Any]]:
    """Every answer, as it came and parsed."""
    paging = api.pagination
    url, params, position, former = api.url, dict(api.params), paging.start, None
    if paging.size_param:
        params[paging.size_param] = str(paging.size)
    for number in range(1, MAX_PAGES + 1):
        if number > 1:
            time.sleep(api.pause)
        if paging.kind in ("page", "offset"):
            params[paging.param] = str(position)
        # Without a total, some APIs say "not found" after the last page.
        counts = paging.kind in ("page", "offset") and not paging.total
        content = _ask(client, url, params, may_end=counts and number > 1)
        if content is None:
            return
        if content == former:
            raise ApiError(
                "Two pages are the same. Check the page parameter, or say where the answer gives "
                "the total."
            )
        document, former = parse(content, api), content
        records = len(find_records(document, api.records))
        if not records and number > 1:
            return
        yield content, document
        if paging.kind in ("page", "offset"):
            position += 1 if paging.kind == "page" else paging.size
            if paging.total and position >= _total(document, paging):
                return
            continue
        following = look_up(document, paging.path)
        if following in (None, "", False):
            return
        if not isinstance(following, str | int):
            raise ReadError(f"'{paging.path}' does not hold what comes next.")
        if paging.kind == "cursor":
            params[paging.param] = str(following)
        else:
            url, params = urljoin(url, str(following)), {}
            home = urlsplit(api.url)
            if urlsplit(url)[:2] == ("http", home.netloc):  # A server behind a proxy says so.
                url = urlsplit(url)._replace(scheme=home.scheme).geturl()
            if urlsplit(url)[:2] != home[:2]:
                raise ApiError("The address of the next page is on another site.")
    raise ApiError(f"More than {MAX_PAGES} pages.")


def _total(document, paging):
    """The first position after the last page."""
    try:
        total = int(look_up(document, paging.total))
    except (TypeError, ValueError):
        raise ReadError(f"'{paging.total}' does not hold a number.") from None
    return paging.start + total


def _contents(api, path):
    if api.pagination.kind == "none":
        yield path.read_bytes()
        return
    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            yield archive.read(name)


def _outline(document):
    if isinstance(document, Mapping):
        return ", ".join(map(str, list(document)[:20]))
    if isinstance(document, list):
        first = document[0] if document else None
        inside = f", the first with {_outline(first)}" if isinstance(first, Mapping) else ""
        return f"a list of {len(document)}{inside}"
    return "a single value"
