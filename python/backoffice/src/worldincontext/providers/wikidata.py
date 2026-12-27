"""Names from Wikidata, asked for in batches."""

import hashlib
import json
from itertools import batched

import requests
from data_bridge import DataProvider, DownloadError
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

_API = "https://www.wikidata.org/w/api.php"
#: The most items that one request can ask for.
_BATCH = 50


def _is_busy(answer):
    # The search says it is busy in an answer that looks normal.
    return (
        answer.status_code == 429
        or "Retry-After" in answer.headers
        or b"too-busy" in answer.content
    )


def ask(session, **query):
    """The answer of the Wikidata API, waiting as long as it asks."""
    query |= {
        "format": "json",
        "formatversion": 2,
        "maxlag": 5,  # Wikimedia asks scripts to step aside when its servers are late.
    }
    try:
        response = call_with_rate_limit(
            lambda: session.get(_API, params=query, timeout=60),
            attempts=5,
            max_wait=300,
            default_wait=60,
            limited=_is_busy,
        )
        response.raise_for_status()
        answer = response.json()
    except (requests.RequestException, RateLimitError) as error:
        raise DownloadError(f"{_API}: {error}") from error
    if "error" in answer:
        raise DownloadError(f"{_API}: {answer['error'].get('info')}")
    return answer


class WikidataProvider(DataProvider):
    """The labels and aliases of Wikidata items.

    Wikimedia limits unidentified clients strictly. Configure ``user_agent`` with the name of
    your site and a way to contact you, such as ``DATA_BRIDGE_WIKIDATA_USER_AGENT``.
    """

    name = "wikidata"
    display_name = "Wikidata"
    site_url = "https://www.wikidata.org/"
    documentation_url = "https://www.wikidata.org/wiki/Wikidata:Data_access"
    config_keys = [*DataProvider.config_keys, "user_agent"]
    publisher = "Wikidata"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = "https://www.wikidata.org/"
    citation = "Wikidata, CC0 1.0, https://www.wikidata.org/"

    def fetch(self, dataset, path, *, items=(), languages=("fr",)):
        """Write the labels and aliases of ``items``, such as ``Q142``, in ``languages``."""
        found = {}
        with requests.Session() as session:
            session.headers["User-Agent"] = (
                self._get_config_or_env("user_agent") or "python-data-bridge"
            )
            # One request after the other, as Wikimedia asks.
            for batch in batched(sorted(set(items)), _BATCH):
                found |= self._ask(session, batch, languages)
        content = json.dumps(found, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _ask(self, session, items, languages):
        answer = ask(
            session,
            action="wbgetentities",
            ids="|".join(items),
            props="labels|aliases",
            languages="|".join(languages),
        )
        found = {}
        for key, entity in answer["entities"].items():
            # An item merged into another one is still known by its former identifier.
            item = entity.get("redirects", {}).get("from", key)
            labels, aliases = entity.get("labels") or {}, entity.get("aliases") or {}
            found[item] = {
                "labels": {language: label["value"] for language, label in labels.items()},
                "aliases": {
                    language: [alias["value"] for alias in values]
                    for language, values in aliases.items()
                },
            }
        return found

    def read(self, path):
        """Yield each item with its labels and aliases by language."""
        yield from json.loads(path.read_bytes()).items()
