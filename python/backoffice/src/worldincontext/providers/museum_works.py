"""The works that museums put forward, with what Wikidata knows of them in French."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from itertools import batched

import requests
from data_bridge import DownloadError, Fact, Rejection
from django_biographies.loading import CreationFact
from django_temporal_core import PartialDate, TemporalRange
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from .wikidata_dates import instant
from .wikidata_people import ARTS
from .wikidata_places import degrees
from .wikidata_query import WikidataQueryProvider, values_of

_BATCH = 250
_AUTHOR, _MOVEMENT = "P170", "P135"
_ITEM = re.compile(r"Q[1-9][0-9]*")
_MOST_AUTHORS = 20


@dataclass(frozen=True, kw_only=True)
class Work:
    """What a museum says of a work."""

    title: str
    url: str
    #: The item of the authors that are on Wikidata.
    authors: tuple[str, ...] = ()
    #: The other ones, who have no life to open: they are told in the description.
    names: tuple[str, ...] = ()
    description: str = ""
    made: str = ""
    valid: TemporalRange = field(
        default_factory=lambda: TemporalRange(PartialDate.unknown(), PartialDate.unknown())
    )
    location: str
    #: The latitude and the longitude.
    point: tuple[str, str]


class MuseumWorksProvider(WikidataQueryProvider):
    """Works by Wikidata item when it has one, so that two sources never give the same one twice.

    The others have the number of the museum. The French title, the movement and the authors come
    from Wikidata, which links to the numbers of the museums.
    """

    abstract = True
    #: The property of Wikidata that has the number of a work in this museum.
    number_property: str
    #: The one that has the number of an artist, if the museum does not give their item.
    artist_property = ""
    #: The start of the code of a work that is not on Wikidata.
    prefix: str

    def collect(self, session, wikidata):
        """What is kept of each work, by its number. ``wikidata`` is the session to ask it."""
        raise NotImplementedError

    def artists(self, kept):
        """The numbers of the artists of a work."""
        return ()

    def work(self, number, kept, artists):
        """The ``Work``. ``artists`` are the items of the artists, by their number."""
        raise NotImplementedError

    def fetch(self, dataset, path):
        with self._open() as wikidata, requests.Session() as session:
            session.headers["User-Agent"] = "python-data-bridge"
            works = self.collect(session, wikidata)
            items = self._items(wikidata, self.number_property, works)
            artists = {}
            if self.artist_property:
                numbers = {one for kept in works.values() for one in self.artists(kept)}
                artists = self._items(wikidata, self.artist_property, numbers)
            known = self._describe(wikidata, sorted(set(items.values())))
            linked = set(known) | {
                value
                for one in known.values()
                for name in (_AUTHOR, _MOVEMENT)
                for value in one.get(name, ())
            }
            linked |= set(artists.values())
            linked |= {
                code
                for number, kept in works.items()
                for code in self.work(number, kept, artists).authors
            }
            labels = {}
            for batch in batched(sorted(linked), 500):
                labels |= self._labels(wikidata, batch)
        content = json.dumps(
            {
                "works": works,
                "items": items,
                "artists": artists,
                "known": known,
                "labels": labels,
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=0,
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels, told = content["labels"], set()
        for number, kept in content["works"].items():
            work = self.work(number, kept, content["artists"])
            item = content["items"].get(number)
            known = content["known"].get(item, {})
            title = " ".join((labels.get(item) or work.title).split())
            code = item or f"{self.prefix}-{number}"
            if not title:
                yield Rejection(number, "This work has no title.")
                continue
            if code in told:
                yield Rejection(number, f"{title}: another number of the museum has the same item.")
                continue
            told.add(code)
            told_by_museum = ". ".join(
                filter(None, (", ".join(work.names).rstrip("."), work.description))
            )
            authors = [one for one in known.get(_AUTHOR, ()) if one in labels]
            authors = authors or [one for one in work.authors if one in labels]
            latitude, longitude = degrees("Point({1} {0})".format(*work.point))
            yield Fact(
                code,
                CreationFact(
                    code=code,
                    name=(title[:1].upper() + title[1:])[:300],
                    domain=ARTS,
                    description=(known.get("fr") or told_by_museum)[:300],
                    # Each one once.
                    authors=tuple((one, labels[one]) for one in dict.fromkeys(authors))[
                        :_MOST_AUTHORS
                    ],
                    movement=", ".join(
                        labels[one] for one in known.get(_MOVEMENT, ()) if one in labels
                    )[:300],
                    made=work.made[:200],
                    valid=work.valid,
                    place_kind="kept",
                    location=work.location[:300],
                    latitude=latitude,
                    longitude=longitude,
                    url=work.url,
                    renown=known.get("pages", 0),
                ),
            )

    def _items(self, session, name, numbers):
        """The item that has each of these numbers."""
        found = defaultdict(set)
        for batch in batched(sorted(numbers), _BATCH):
            values = " ".join(json.dumps(number) for number in batch)
            for row in self._ask(
                session,
                f"SELECT ?item ?number WHERE {{ VALUES ?number {{ {values} }}"
                f" ?item wdt:{name} ?number }}",
            ):
                found[row["number"]].add(row["item"])
        return {
            number: min(items, key=lambda item: (len(item), item))
            for number, items in found.items()
        }

    def _describe(self, session, items):
        known = {item: {} for item in items}
        for batch in batched(items, _BATCH):
            chosen = f"VALUES ?item {{ {values_of(batch)} }}"
            for row in self._ask(
                session, f"SELECT ?item ?pages WHERE {{ {chosen} ?item wikibase:sitelinks ?pages }}"
            ):
                known[row["item"]]["pages"] = int(row["pages"])
            for row in self._ask(
                session,
                f"SELECT ?item ?text WHERE {{ {chosen} ?item schema:description ?text"
                " FILTER(LANG(?text) = 'fr') }",
            ):
                known[row["item"]]["fr"] = row["text"]
            for row in self._ask(
                session,
                f"SELECT ?item ?property ?value WHERE {{ {chosen} VALUES (?p ?property) {{"
                f" (wdt:{_AUTHOR} '{_AUTHOR}') (wdt:{_MOVEMENT} '{_MOVEMENT}') }}"
                " ?item ?p ?value }",
            ):
                # An unknown author has an address in place of an item.
                if _ITEM.fullmatch(row["value"]):
                    known[row["item"]].setdefault(row["property"], []).append(row["value"])
        for one in known.values():
            for name in (_AUTHOR, _MOVEMENT):
                if name in one:
                    one[name].sort()
        return known


def answer(session, url, **params):
    """The JSON that a museum answers. None if it does not have this work any more."""
    try:
        response = call_with_rate_limit(
            lambda: session.get(url, params=params, timeout=60),
            attempts=5,
            max_wait=300,
            default_wait=30,
            # The Met refuses in this way for a short time.
            limited=lambda response: (
                response.status_code in {403, 429} and not _wants_a_browser(response)
            ),
        )
        if _wants_a_browser(response):
            raise DownloadError(
                f"{url}: the site only answers to browsers ({response.status_code}). "
                "Waiting changes nothing: use another access that it gives to programs."
            )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, RateLimitError, ValueError) as error:
        raise DownloadError(f"{url}: {error}") from error


def _wants_a_browser(response):
    """Whether a page that checks the browser came in place of the answer."""
    return response.headers.get("cf-mitigated") == "challenge"


def years(first, last, text=""):
    """When a work was made, in words and as a range, from two years: -10 is 10 BC.

    ``text`` is what the museum writes, such as `ca. 1400` for the years from 1375 to 1425.
    """
    if not first or not last or first > last or last > date.today().year:
        return "", TemporalRange(PartialDate.unknown(), PartialDate.unknown())
    if last < 0:
        # It was there on every day of the map.
        valid = TemporalRange(PartialDate.open(), PartialDate.day(date(1, 1, 1)))
    elif first == last:
        valid = instant(PartialDate.year(first))
    else:
        valid = instant(PartialDate.between(date(max(first, 1), 1, 1), date(last, 12, 31)))
    about = "vers " if re.match(r"ca?\. ", text) or "vers" in text else ""
    if written := re.fullmatch(r"(?:ca?\. )?(\d{3,4}(?:[–-]\d{2,4})?)", text):
        return about + written[1].replace("-", "–"), valid
    words = [f"{-year} av. J.-C." if year < 0 else f"{year}" for year in (first, last)]
    if first == last:
        words = words[:1]
    elif last < 0:
        words[0] = f"{-first}"
    return about + "–".join(words), valid
