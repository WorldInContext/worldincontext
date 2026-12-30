"""What happened each day since 2020, from the French Wikipedia: it has one page a month."""

import hashlib
import json
import re
import time
import zipfile
from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from html.parser import HTMLParser
from itertools import batched
from urllib.parse import quote, urlsplit

import requests
from data_bridge import DownloadError, Fact, Rejection
from django_events.loading import EventFact
from django_temporal_core import TemporalRange
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from .files import write_archive
from .wikidata import WikidataProvider, _is_busy
from .wikidata_events import _TOO_LARGE, WIKIDATA
from .wikidata_query import WikidataQueryProvider

NEWS = "news"
_SITE = "https://fr.wikipedia.org"
_API = f"{_SITE}/w/api.php"
_FIRST = (2020, 1)
_MONTHS = (
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"
).split()
_PLACES = "places.json"
_BATCH = 200
#: Lists of people who died, notes and links to other pages.
_LEFT_OUT = re.compile(
    r"décès|naissance|note|référence|voir aussi|articles? connexe|sommaire", re.I
)
_TITLE = 300

_MONTH = "|".join(_MONTHS)
_DAY = rf"(\d{{1,2}})(?:\s?er)?(?:\s+({_MONTH}))?(?:\s+(\d{{4}}))?"
#: « 3 janvier : », « 2 décembre - 5 décembre 2026 : », « Du 1er au 6 : », « À partir du 8 : »
_DATED = re.compile(
    rf"(?:à partir du\s+|du\s+|le\s+)?{_DAY}(?:\s*(?:-|–|—|aux?|et)\s*{_DAY})?\s*:\s*", re.I
)


class WikipediaNewsProvider(WikidataQueryProvider):
    """Written by volunteers, one or two events a day. Wikidata says which linked pages are places.

    Identify yourself with ``DATA_BRIDGE_WIKIDATA_USER_AGENT``: others wait much longer.
    """

    name = "wikipedia_news"
    display_name = "Wikipédia en français, événements du mois"
    site_url = f"{_SITE}/wiki/Portail:Actualité"
    documentation_url = "https://www.mediawiki.org/wiki/API:Parsing_wikitext"
    publisher = "Les contributeurs de Wikipédia"
    license = "CC BY-SA 4.0"
    license_url = "https://creativecommons.org/licenses/by-sa/4.0/deed.fr"
    dataset_url = _API
    citation = "Wikipédia en français, pages des mois"

    #: Wikimedia slows down whoever asks for much: a run stops there, and the next one goes on.
    budget = timedelta(minutes=25)

    def fetch(self, dataset, path, former=None):
        """The pages that ``former`` has are kept, except the last two months: they still change."""
        today = date.today()
        months = list(_months(today))
        known = {}
        if former:
            known = {name: former.read(name).decode() for name in former.namelist()}
            known.pop(_PLACES, None)
        deadline = time.monotonic() + self.budget.total_seconds()
        with requests.Session() as session:
            agent = WikidataProvider()._get_config_or_env("user_agent")
            session.headers["User-Agent"] = agent or "python-data-bridge"
            for place, (year, month) in enumerate(reversed(months)):
                name = f"{year}-{month:02}.html"
                if name in known and place > 1:
                    continue
                if time.monotonic() > deadline:
                    break
                try:
                    if page := self._page(session, dataset.url, _page_name(year, month)):
                        known[name] = page
                except DownloadError:
                    if not known:
                        raise
                    break  # What is already there must not be lost.
        titles = {
            title
            for name, page in known.items()
            for _, item in _items(page)
            for title in item.links
        }
        with self._open() as session:
            places = self._places(session, titles)
        members = {name: known[name] for name in sorted(known)}
        members[_PLACES] = json.dumps(places, ensure_ascii=False, sort_keys=True, indent=0)
        return write_archive(members, path)

    def _page(self, session, url, title):
        """The HTML of a page, or nothing if nobody has written it yet."""
        query = {
            "action": "parse",
            "page": title,
            "prop": "text",
            "disableeditsection": 1,
            "redirects": 1,
            "format": "json",
            "formatversion": 2,
            "maxlag": 5,
        }
        try:
            response = call_with_rate_limit(
                lambda: session.get(url, params=query, timeout=60),
                attempts=8,
                max_wait=300,
                default_wait=30,
                limited=_is_busy,
            )
            response.raise_for_status()
            answer = response.json()
        except (requests.RequestException, RateLimitError, ValueError) as error:
            raise DownloadError(f"{title}: {error}") from error
        if "error" in answer:
            if answer["error"].get("code") == "missingtitle":
                return None
            raise DownloadError(f"{title}: {answer['error'].get('info')}")
        # The remarks of the server are not the same twice.
        return re.sub(r"<!--.*?-->", "", answer["parse"]["text"], flags=re.S)

    def _places(self, session, titles):
        """The item and the countries of the pages that are about a place, by title."""
        found = {}
        for batch in batched(sorted(titles), _BATCH):
            names = " ".join(f"{json.dumps(title, ensure_ascii=False)}@fr" for title in batch)
            for row in self._ask(
                session,
                f"SELECT DISTINCT ?name ?item ?country WHERE {{ VALUES ?name {{ {names} }}"
                f" ?page schema:name ?name ; schema:isPartOf <{_SITE}/> ; schema:about ?item ."
                " ?item wdt:P625 ?point ."
                # The seat of an organization is not where the event happened.
                " FILTER NOT EXISTS { ?item wdt:P159 ?seat }"
                # Neither is the middle of the region where an armed group fights.
                " FILTER NOT EXISTS { ?item wdt:P3461 ?state }"
                " OPTIONAL { ?item wdt:P17 ?country } }",
            ):
                place = found.setdefault(row["name"], {"item": row["item"], "countries": []})
                if "country" in row:
                    place["countries"] = sorted({*place["countries"], row["country"]})
        return found

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            places = json.loads(archive.read(_PLACES))
            for name in archive.namelist():
                if name == _PLACES:
                    continue
                year, month = (int(part) for part in name.removesuffix(".html").split("-"))
                yield from _news(archive.read(name).decode(), year, month, places)


def _months(today):
    year, month = _FIRST
    while (year, month) <= (today.year, today.month):
        yield year, month
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)


def _page_name(year, month):
    return f"{_MONTHS[month - 1].capitalize()} {year}"


def _news(page, year, month, places):
    source = f"{_SITE}/wiki/{quote(_page_name(year, month).replace(' ', '_'))}"
    seen = Counter()
    for dates, item in _items(page):
        text = item.text.rstrip(" ;.,")
        words = text[:60]
        key = f"{year}-{month:02}/{dates or '?'}/{(item.links or [words])[0]}"[:200]
        seen[key] += 1
        if seen[key] > 1:
            key += f"/{seen[key]}"
        try:
            valid = _period(dates, year, month)
        except ValueError as error:
            yield Rejection(key, f"{words}: {error}")
            continue
        text = text[:1].upper() + text[1:]
        yield Fact(
            key,
            EventFact(
                category=NEWS,
                code=hashlib.sha256(key.encode()).hexdigest()[:20],
                title=_shortened(text),
                note=text if len(text) > _TITLE else "",
                valid=valid,
                places=tuple((WIKIDATA, place) for place in _located(item.links, places)),
                citation=", ".join([source, *item.sites]),
            ),
        )


def _shortened(text):
    if len(text) <= _TITLE:
        return text
    start = text[: _TITLE - 1]
    end = start.rfind(". ")  # A whole sentence, if it says enough.
    return start[: end + 1] if end > 80 else f"{start.rsplit(' ', 1)[0].rstrip(',;:')}…"


def _located(links, places):
    """The items of the places, without a country when a place inside it is there."""
    found = {
        places[title]["item"]: places[title]["countries"] for title in links if title in places
    }
    inside = {
        country for item, countries in found.items() for country in countries if country != item
    }
    return [item for item in found if item not in inside and item not in _TOO_LARGE]


def _period(dates, year, month):
    match = _DATED.match(dates)
    if match is None:
        raise ValueError("no day.")
    day, its_month, its_year, last, last_month, last_year = match.groups()
    end_month = _MONTHS.index((last_month or its_month or _MONTHS[month - 1]).lower()) + 1
    # A page can speak of the first days of the next month, or of the last ones of the previous.
    end_year = int(last_year or its_year or year + (end_month < month and month == 12))
    start_month = _MONTHS.index(its_month.lower()) + 1 if its_month else end_month
    start_year = int(its_year or end_year - (start_month > end_month))
    for one_year, one_month, one_day in (
        (start_year, start_month, day),
        (end_year, end_month, last or day),
    ):
        if not 1 <= int(one_day) <= monthrange(one_year, one_month)[1]:
            raise ValueError(f"« {dates.strip()} » is not a day.")
    start = date(start_year, start_month, int(day))
    end = date(end_year, end_month, int(last or day))
    if not timedelta(0) <= end - start <= timedelta(days=366):
        raise ValueError(f"« {dates.strip()} » does not make sense.")
    return TemporalRange(start, end + timedelta(days=1))


class _Node:
    """An entry of a list: its words, the pages it links to, its notes, and the entries under it."""

    def __init__(self):
        self.pieces, self.links, self.notes, self.entries = [], [], [], []
        self.sites = []

    @property
    def text(self):
        text = " ".join("".join(self.pieces).split())
        return re.sub(r"\s+([.,)])", r"\1", text)


class _Reader(HTMLParser):
    """The dated lists of a page, under the headings that are about events."""

    _HEADING = {"h2", "h3", "h4"}
    _VOID = {"br", "img", "hr", "input", "link", "meta", "wbr", "source"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.entries, self.sites = [], {}
        self.open = []  # The entries that are not closed yet.
        self.heading, self.is_left_out = None, {}
        self.hidden = 0  # Inside something that is not a sentence.
        self.note = None
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag in self._VOID:
            if tag == "br" and self.open:
                self.open[-1].pieces.append(" ")
            return
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        hides = tag in ("style", "script", "table", "figure") or bool(
            {"reference", "toc", "navbox", "bandeau-container", "thumb", "noprint"} & {*classes}
        )
        self.stack.append((tag, hides))
        self.hidden += hides
        if tag in self._HEADING:
            self.heading = []
        elif tag == "li":
            if (name := attrs.get("id") or "").startswith("cite_note"):
                self.note = name
            else:
                self.open.append(_Node())
        elif tag == "a":
            href = attrs.get("href") or ""
            if self.note:
                if "external" in classes and self.note not in self.sites:
                    host = urlsplit(href).hostname or ""
                    self.sites[self.note] = host.removeprefix("www.")
            elif self.open and href.startswith("#cite_note"):
                self.open[-1].notes.append(href[1:])
            elif self.open and not self.hidden and href.startswith("/wiki/"):
                self.open[-1].links.append(attrs.get("title") or "")

    def handle_endtag(self, tag):
        if tag in self._VOID or not any(tag == one for one, _ in self.stack):
            return
        while self.stack:
            one, hides = self.stack.pop()
            self.hidden -= hides
            if one == "li":
                self._close()
            if one == tag:
                break
        if tag in self._HEADING and self.heading is not None:
            left_out = bool(_LEFT_OUT.search("".join(self.heading)))
            level = int(tag[1])
            self.is_left_out = {
                known: value for known, value in self.is_left_out.items() if known < level
            } | {level: left_out}
            self.heading = None

    def _close(self):
        if self.note:
            self.note = None
            return
        if not self.open:
            return
        entry = self.open.pop()
        if self.open:
            self.open[-1].entries.append(entry)
        elif not self.hidden and not any(self.is_left_out.values()):
            self.entries.append(entry)

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        elif self.open and not self.hidden:
            self.open[-1].pieces.append(data)


def _items(page):
    """The dates of each event, as they are written, with what is said of it."""
    reader = _Reader()
    reader.feed(page)
    reader.close()
    for entry in reader.entries:
        yield from _flat(entry, "", reader.sites)


def _flat(entry, dates, sites):
    text = entry.text
    if match := _DATED.match(text):
        dates, text = match.group(), text[match.end() :]
    if not text.strip(" .;:"):
        # Only a day: it is the one of the entries under it.
        for below in entry.entries:
            yield from _flat(below, dates, sites)
        return
    whole = _Node()
    whole.pieces = [text, *(f" {below.text}" for below in entry.entries)]
    for one in (entry, *entry.entries):
        # The link of a day itself is not about the event.
        whole.links += [t for t in one.links if not re.fullmatch(rf"\d+(er)? ({_MONTH})", t)]
        whole.sites += [sites[note] for note in one.notes if note in sites]
    whole.links = list(dict.fromkeys(filter(None, whole.links)))
    whole.sites = list(dict.fromkeys(filter(None, whole.sites)))
    yield dates, whole
