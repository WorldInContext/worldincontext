"""Questions to the query service of Wikidata."""

import time
from collections import defaultdict

import requests
from data_bridge import DataProvider, DownloadError
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from .wikidata import WikidataProvider

_SERVICE = "https://query.wikidata.org/sparql"
_ENTITY = "http://www.wikidata.org/entity/"
_ATTEMPTS = 4
#: Of the names, the preferred ones first.
LANGUAGES = ("fr", "mul", "en", "de", "es", "it")


class WikidataQueryProvider(DataProvider):
    """Asks one question after the other, in batches, as Wikimedia wants.

    It identifies itself like ``WikidataProvider``, with ``DATA_BRIDGE_WIKIDATA_USER_AGENT``.
    """

    abstract = True
    site_url = "https://www.wikidata.org/"
    documentation_url = "https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service"
    publisher = "Wikidata"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = _SERVICE
    citation = "Wikidata, CC0 1.0"

    def _open(self):
        session = requests.Session()
        agent = WikidataProvider()._get_config_or_env("user_agent")
        session.headers["User-Agent"] = agent or "python-data-bridge"
        session.headers["Accept"] = "application/sparql-results+json"
        return session

    def _ask(self, session, query):
        """The rows of the answer, with the bare identifiers of the items."""
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                response = call_with_rate_limit(
                    lambda: session.post(_SERVICE, data={"query": query}, timeout=90),
                    attempts=5,
                    max_wait=300,
                    default_wait=60,
                )
                response.raise_for_status()
                rows = response.json()["results"]["bindings"]  # Cut short when it took too long.
                break
            except (requests.RequestException, ValueError, KeyError) as error:
                refused = getattr(getattr(error, "response", None), "status_code", 500) < 500
                if refused or attempt == _ATTEMPTS:
                    raise DownloadError(f"{_SERVICE}: {error}") from error
                time.sleep(5 * 2**attempt)
            except RateLimitError as error:
                raise DownloadError(f"{_SERVICE}: {error}") from error
        return [
            {name: cell["value"].removeprefix(_ENTITY) for name, cell in row.items()}
            for row in rows
        ]

    def _labels(self, session, items):
        """The name of each item that has one, in the first language that names it."""
        found = defaultdict(dict)
        languages = ", ".join(f"'{language}'" for language in LANGUAGES)
        for row in self._ask(
            session,
            f"SELECT ?item ?label (LANG(?label) AS ?language) WHERE {{ VALUES ?item"
            f" {{ {values_of(items)} }} ?item rdfs:label ?label"
            f" FILTER(LANG(?label) IN ({languages})) }}",
        ):
            found[row["item"]][row["language"]] = row["label"]
        return {
            item: next(labels[language] for language in LANGUAGES if language in labels)
            for item, labels in found.items()
        }


def values_of(items):
    """Items as a list of values of a query."""
    return " ".join(f"wd:{item}" for item in items)
