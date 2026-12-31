"""The ten largest fortunes of each year since 1987, from the English Wikipedia."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from html.parser import HTMLParser
from itertools import batched

import requests
from data_bridge import DownloadError, Rejection
from django.utils.text import slugify
from django_temporal_core import TemporalRange
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from worldincontext.links.records import (
    FORTUNE,
    ORGANIZATION,
    PERSON,
    RANKED,
    LinkRecord,
    Partner,
)

from .wikidata import _is_busy
from .wikidata_query import WikidataQueryProvider, values_of

_SITE = "https://en.wikipedia.org"
_PAGE = "The World's Billionaires"
_URL = f"{_SITE}/wiki/The_World%27s_Billionaires"
_BATCH = 50
#: A party like any other: it leads to the persons who are in it.
_RANKING = Partner("largest-fortunes", "Dix premières fortunes du monde", ORGANIZATION)
#: Fewer years or rows than this: the page no longer has the form that is read here.
_YEARS, _ROWS = 38, 8
#: As the page writes them. A new one is listed in the problems of the import.
_COUNTRIES = {
    "Brazil": "BRA",
    "Canada": "CAN",
    "China": "CHN",
    "France": "FRA",
    "Germany": "DEU",
    "Hong Kong": "HKG",
    "India": "IND",
    "Italy": "ITA",
    "Japan": "JPN",
    "Mexico": "MEX",
    "Russia": "RUS",
    "Saudi Arabia": "SAU",
    "South Africa": "ZAF",
    "South Korea": "KOR",
    "Spain": "ESP",
    "Sweden": "SWE",
    "Switzerland": "CHE",
    "Taiwan": "TWN",
    "United Kingdom": "GBR",
    "United States": "USA",
    "West Germany": "DEU",
}
_COUNTRY = re.compile("|".join(sorted(_COUNTRIES, key=len, reverse=True)))
_WORTH = re.compile(r"\$\s*(\d+(?:\.\d+)?)\s*billion", re.I)
_SHARED = re.compile(r"\s*(?:&|and)\s+(?:family|brothers|siblings)\W*$", re.I)
_GROUP = re.compile(r"(.+) (family|families|brothers)")


class WikipediaFortunesProvider(WikidataQueryProvider):
    """Volunteers copy there the first ten of the yearly list of Forbes, which is not open data."""

    name = "wikipedia_fortunes"
    display_name = "Wikipédia en anglais, plus grandes fortunes"
    site_url = _URL
    documentation_url = "https://www.mediawiki.org/wiki/API:Parsing_wikitext"
    publisher = "Les contributeurs de Wikipédia"
    license = "CC BY-SA 4.0"
    license_url = "https://creativecommons.org/licenses/by-sa/4.0/deed.fr"
    dataset_url = f"{_SITE}/w/api.php"
    citation = "Wikipédia en anglais, « The World's Billionaires », d'après Forbes"

    def fetch(self, dataset, path):
        with self._open() as session:
            query = {"action": "parse", "page": _PAGE, "prop": "text", "disableeditsection": 1}
            rows = _rows(_answer(session, dataset.url, query)["parse"]["text"])
            _check(rows)
            items = _items(session, dataset.url, {link for row in rows for link in row["links"]})
            for row in rows:
                row["items"] += [items[link] for link in row.pop("links") if link in items]
            known = sorted({item for row in rows for item in row["items"]})
            content = {
                "rows": rows,
                "labels": self._labels(session, known),
                "persons": self._of_class(session, known, "wdt:P31 wd:Q5"),
                "families": self._of_class(session, known, "wdt:P31/wdt:P279* wd:Q8436"),
            }
        text = json.dumps(content, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(text)
        return hashlib.sha256(text).hexdigest()

    def _of_class(self, session, items, path):
        query = (
            f"SELECT DISTINCT ?item WHERE {{ VALUES ?item {{ {values_of(items)} }} ?item {path} }}"
        )
        return sorted(row["item"] for row in self._ask(session, query))

    def read(self, path):
        content = json.loads(path.read_bytes())
        for row in content["rows"]:
            key = f"{row['year']}/{slugify(row['name'])}"
            worth = _WORTH.search(row["worth"])
            if not worth:
                yield Rejection(key, f"{row['name']}: « {row['worth']} » is not an amount.")
                continue
            about = {
                "valid": TemporalRange.whole_year(row["year"]),
                "value": int(Decimal(worth[1]) * 10**9),
                "title": _title(row),
                "evidence": f"{_URL}#{row['anchor']}",
            }
            person = _person(row, content)
            yield LinkRecord(
                key=f"{key}/world", kind=RANKED, origin=person, destination=_RANKING, **about
            )
            countries = {_COUNTRIES[name]: name for name in _COUNTRY.findall(row["country"])}
            if not countries:
                yield Rejection(f"{key}/country", f"{row['name']}: country « {row['country']} ».")
            for code, country in countries.items():
                yield LinkRecord(
                    key=f"{key}/{code}",
                    kind=FORTUNE,
                    origin=Partner(code, country),
                    destination=person,
                    **about,
                )


def _answer(session, url, query):
    try:
        response = call_with_rate_limit(
            lambda: session.get(
                url,
                params={"format": "json", "formatversion": 2, "redirects": 1, "maxlag": 5, **query},
                timeout=60,
            ),
            attempts=8,
            max_wait=300,
            default_wait=30,
            limited=_is_busy,
        )
        response.raise_for_status()
        answer = response.json()
    except (requests.RequestException, RateLimitError, ValueError) as error:
        raise DownloadError(f"{_PAGE}: {error}") from error
    if "error" in answer:
        raise DownloadError(f"{_PAGE}: {answer['error'].get('info')}")
    return answer


def _items(session, url, titles):
    """The Wikidata item of each page, even when the link goes through a former title."""
    found = {}
    for batch in batched(sorted(titles), _BATCH):
        query = {"action": "query", "prop": "pageprops", "ppprop": "wikibase_item"}
        answer = _answer(session, url, {**query, "titles": "|".join(batch)})["query"]
        moved = {
            step["from"]: step["to"]
            for name in ("normalized", "redirects")
            for step in answer.get(name, ())
        }
        items = {
            page["title"]: page["pageprops"]["wikibase_item"]
            for page in answer["pages"]
            if "pageprops" in page
        }
        for title in batch:
            target = title
            for _ in range(3):
                target = moved.get(target, target)
            if target in items:
                found[title] = items[target]
    return found


def _check(rows):
    years = Counter(row["year"] for row in rows)
    if len(years) < _YEARS or min(years.values()) < _ROWS:
        raise DownloadError(f"{_PAGE}: the yearly tables were not recognised: {dict(years)}.")


def _title(row):
    title = f"n° {row['rank']} mondial"
    return f"{title}, famille comprise" if _SHARED.search(row["name"]) else title


def _person(row, content):
    """By their item, as in the other imports. Brothers counted together are one party."""
    items, name = row["items"], _SHARED.sub("", row["name"])
    if group := _GROUP.fullmatch(name):
        # Their link can lead to one of them, or to their company.
        words = "frères" if group[2] == "brothers" else "famille"
        name = f"{words} {group[1]}".replace(" & ", " et ")
        items = [item for item in items if item in content["families"]]
        scheme = ORGANIZATION
    else:
        name = name.replace(" and ", " et ")
        items = [item for item in items if item in content["persons"]]
        scheme = PERSON
    if not items:
        return Partner(f"wikipedia:{slugify(name)}", name, scheme)
    label = name
    if len(items) == 1 and scheme == PERSON:
        label = content["labels"].get(items[0], name)
    return Partner("-".join(items), label, scheme)


def _rows(page):
    reader = _Reader()
    reader.feed(page)
    reader.close()
    rows = []
    for anchor, table in reader.tables:
        columns = [cell["text"].casefold() for cell in table[0]]
        places = {
            name: next((i for i, text in enumerate(columns) if text.startswith(name)), None)
            for name in ("no.", "name", "net worth", "nationality")
        }
        if None in places.values():
            continue
        for cells in table[1:]:
            if len(cells) <= max(places.values()):
                continue
            rank, name, worth, country = (cells[place] for place in places.values())
            number = re.match(r"\d+", rank["text"])
            if not number:
                continue
            rows.append(
                {
                    "year": int(anchor[:4]),
                    "anchor": anchor,
                    "rank": int(number[0]),
                    "name": re.sub(r"\s*\[\w+\]|\*+$", "", name["text"]).strip(),
                    "links": name["links"],
                    "items": name["items"],
                    "worth": worth["text"],
                    "country": country["text"],
                }
            )
    return rows


class _Reader(HTMLParser):
    """The tables that follow a heading that starts with a year, cell by cell."""

    _VOID = frozenset({"br", "img", "hr", "input", "link", "meta", "wbr", "source"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.anchor = None
        self.cell = None
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.hidden or tag in ("style", "script", "sup"):
            if tag not in self._VOID:
                self.hidden.append(tag)
            return
        if tag in ("h2", "h3"):
            name = attrs.get("id") or ""
            self.anchor = name if re.match(r"(19|20)\d\d\b", name) else None
        elif tag == "table" and self.anchor:
            self.tables.append((self.anchor, []))
        elif not self.anchor or not self.tables:
            return
        elif tag == "tr":
            self.tables[-1][1].append([])
        elif tag in ("td", "th") and self.tables[-1][1]:
            self.cell = defaultdict(list)
        elif tag == "br" and self.cell is not None:
            self.cell["pieces"].append(" ")
        elif tag == "a" and self.cell is not None:
            href = attrs.get("href") or ""
            if item := re.search(r"wikidata\.org/wiki/(?:Special:EntityPage/)?(Q\d+)", href):
                self.cell["items"].append(item[1])
            elif href.startswith("/wiki/"):
                self.cell["links"].append(attrs.get("title") or "")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag in self.hidden:
                while self.hidden.pop() != tag:
                    pass
            return
        if tag in ("td", "th") and self.cell is not None:
            self.tables[-1][1][-1].append(
                {
                    "text": " ".join("".join(self.cell["pieces"]).split()),
                    "links": list(dict.fromkeys(self.cell["links"])),
                    "items": self.cell["items"],
                }
            )
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None and not self.hidden:
            self.cell["pieces"].append(data)
