"""The news media of the world, their owners, and the owners of these, from Wikidata."""

import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import batched

from data_bridge import Rejection
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.links.records import (
    MEDIA,
    ORGANIZATION,
    OWNS,
    PERSON,
    PUBLISHES,
    LinkRecord,
    Partner,
)
from worldincontext.providers.wikidata_events import _after, _date
from worldincontext.providers.wikidata_query import WikidataQueryProvider, values_of

#: What a media is, in the order to choose when an item is of several classes.
_KINDS = {
    "Q192283": "Agence de presse",
    "Q1110794": "Quotidien",
    "Q11032": "Journal",
    "Q1684600": "Magazine d'actualité",
    "Q14350": "Radio",
    "Q2001305": "Chaîne de télévision",
    "Q561068": "Chaîne de télévision",
    "Q1616075": "Station de télévision",
    "Q15265344": "Radio et télévision",
    "Q17232649": "Site d'information",
}
#: The number of Wikipedias that must have a page about a media.
_PAGES = 10
_BATCH = 300
#: Classes in one question about what they are.
_CLASSES = 60
_ORGANIZATION = "Q43229"
#: How many owners to climb from a media: its company, its group, the holding, the family.
_LEVELS = 4
_OWNER, _PARENT = "P127", "P749"
_CREATED, _PUBLISHED, _CLOSED, _ENDED = "P571", "P577", "P576", "P582"
_BORN, _DIED = "P569", "P570"
_DATES = (_CREATED, _PUBLISHED, _BORN, _CLOSED, _ENDED, _DIED)
#: ISO codes of countries that are no more. The map knows these by their item.
_WITHDRAWN = {"BYS", "CSK", "DDR", "SCG", "SUN", "YUG"}
#: Countries whose code is only on the item of their realm.
_REALMS = {"Q55": "NLD", "Q35": "DNK", "Q756617": "DNK"}
#: Without a date, an owner was one when this import was written.
_CHECKED_ON = date(2026, 12, 30)
_PREFERRED = "http://wikiba.se/ontology#PreferredRank"


class WikidataMediaProvider(WikidataQueryProvider):
    """Written by volunteers. The best known media, when at least one owner is given."""

    name = "wikidata_media"
    display_name = "Wikidata, médias"

    def fetch(self, dataset, path):
        with self._open() as session:
            media, countries = {}, defaultdict(set)
            for class_ in _KINDS:
                for row in self._ask(
                    session,
                    f"SELECT DISTINCT ?item ?country WHERE {{ ?item wdt:P31 wd:{class_} ;"
                    " wikibase:sitelinks ?pages ; wdt:P17|wdt:P495 ?country ;"
                    f" wdt:{_OWNER}|wdt:{_PARENT} ?owner . FILTER(?pages >= {_PAGES}) }}",
                ):
                    media.setdefault(row["item"], class_)
                    countries[row["item"]].add(row["country"])
            owned, seen, wanted = [], set(), set(media)
            for _ in range(_LEVELS):
                rows = [
                    row
                    for batch in batched(sorted(wanted), _BATCH)
                    for row in self._owners(session, batch)
                ]
                owned += rows
                seen |= wanted
                wanted = {row["owner"] for row in rows} - seen
                # Nobody owns a person, and a country is where the climb ends.
                wanted -= self._described(session, wanted, "P31", "wd:Q5").keys()
                wanted -= self._described(session, wanted, "P298").keys()
            items = sorted(
                {*media, *(row[name] for row in owned for name in ("item", "owner"))}
                | {country for found in countries.values() for country in found}
            )
            content = {
                "media": media,
                "countries": {item: sorted(found) for item, found in countries.items()},
                "owned": sorted(owned, key=lambda row: sorted(row.items())),
                "persons": sorted(self._described(session, items, "P31", "wd:Q5")),
                "codes": self._described(session, items, "P298"),
                "lives": self._lives(session, items),
                "labels": {},
            }
            for batch in batched(items, _BATCH):
                content["labels"] |= self._labels(session, batch)
        text = json.dumps(content, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(text)
        return hashlib.sha256(text).hexdigest()

    def _owners(self, session, items):
        return self._ask(
            session,
            "SELECT DISTINCT ?item ?property ?owner ?rank ?share ?start ?startPrecision ?end"
            f" ?endPrecision WHERE {{ VALUES ?item {{ {values_of(items)} }}"
            f" VALUES (?p ?ps ?property) {{ (p:{_OWNER} ps:{_OWNER} '{_OWNER}')"
            f" (p:{_PARENT} ps:{_PARENT} '{_PARENT}') }}"
            " ?item ?p ?statement . ?statement ?ps ?owner ; wikibase:rank ?rank ."
            " FILTER(?rank != wikibase:DeprecatedRank && ISIRI(?owner)"
            " && STRSTARTS(STR(?owner), STR(wd:Q)))"
            " OPTIONAL { ?statement pq:P1107 ?share }"
            " OPTIONAL { ?statement pqv:P580 [ wikibase:timeValue ?start ;"
            " wikibase:timePrecision ?startPrecision ] }"
            " OPTIONAL { ?statement pqv:P582 [ wikibase:timeValue ?end ;"
            " wikibase:timePrecision ?endPrecision ] } }",
        )

    def _described(self, session, items, property_, value="?value"):
        """The value of a property for the items that have it, or that have this very value."""
        found = {}
        for batch in batched(sorted(items), _BATCH):
            for row in self._ask(
                session,
                f"SELECT ?item ?value WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                f" ?item wdt:{property_} {value} }}",
            ):
                found[row["item"]] = min(row.get("value", ""), found.get(row["item"], "~"))
        return found

    def _lives(self, session, items):
        """The first and the last date of each item, whatever the property that says it."""
        names = " ".join(f"(p:{name} psv:{name} '{name}')" for name in _DATES)
        found = defaultdict(lambda: defaultdict(list))
        for batch in batched(items, _BATCH):
            for row in self._ask(
                session,
                "SELECT DISTINCT ?item ?property ?time ?precision WHERE {"
                f" VALUES ?item {{ {values_of(batch)} }} VALUES (?p ?v ?property) {{ {names} }}"
                " ?item ?p ?s . ?s a wikibase:BestRank ;"
                " ?v [ wikibase:timeValue ?time ; wikibase:timePrecision ?precision ] }",
            ):
                found[row["item"]][row["property"]].append([row["time"], row["precision"]])
        return {
            item: {name: sorted(dates) for name, dates in life.items()}
            for item, life in found.items()
        }

    def _organizations(self, session, items, *, roots=(_ORGANIZATION,)):
        """Those of these classes. Neither houses, nor boats, nor works of art: they say where
        somebody lives."""
        classes = defaultdict(set)
        for batch in batched(sorted(items), _BATCH):
            query = (
                f"SELECT DISTINCT ?item ?class WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                " ?item wdt:P31 ?class }"
            )
            for row in self._ask(session, query):
                classes[row["class"]].add(row["item"])
        found = set()
        # Class by class: from the items, the service takes more than its minute.
        for batch in batched(sorted(classes), _CLASSES):
            query = (
                f"SELECT DISTINCT ?class WHERE {{ VALUES ?class {{ {values_of(batch)} }}"
                f" VALUES ?root {{ {values_of(roots)} }} ?class wdt:P279* ?root }}"
            )
            for row in self._ask(session, query):
                found |= classes[row["class"]]
        return found

    def read(self, path):
        content = json.loads(path.read_bytes())
        yield from _published(content)
        pairs = defaultdict(list)
        for row in content["owned"]:
            pairs[row["owner"], row["item"]].append(row)
        preferred = {
            (row["item"], row["property"]) for row in content["owned"] if row["rank"] == _PREFERRED
        }
        for (owner, item), rows in sorted(pairs.items()):
            yield from _owned(owner, item, rows, preferred, content)


def _published(content):
    for item, class_ in content["media"].items():
        for country in content["countries"][item]:
            key = f"media/{item}/{country}"
            try:
                yield LinkRecord(
                    key=key,
                    kind=PUBLISHES,
                    origin=_country(country, content),
                    destination=_partner(item, content),
                    valid=_life(item, content),
                    title=_KINDS[class_],
                    evidence=f"https://www.wikidata.org/wiki/{item}",
                )
            except ValueError as error:
                yield Rejection(key, f"{content['labels'].get(item, item)}: {error}")


def _owned(owner, item, rows, preferred, content, *, kind=OWNS, prefix="", destination=None):
    name = " → ".join(content["labels"].get(one, one) for one in (owner, item))
    # The parent company is often also given as the owner.
    rows = [row for row in rows if row["property"] == _OWNER] or rows
    dated = [row for row in rows if "start" in row or "end" in row]
    # Without a date, only the statements that Wikidata puts first: the others are in the past.
    current = [
        row for row in rows if row["rank"] == _PREFERRED or (item, row["property"]) not in preferred
    ]
    if not (dated or current):
        yield Rejection(f"{prefix}{owner}/{item}", f"{name}: a former owner, without a date.")
    last = None
    for row in sorted(dated or current[:1], key=lambda row: row.get("start", "")):
        key = f"{prefix}{owner}/{item}/{row.get('start', '?')}"
        try:
            valid = _period(row, _life(item, content), _life(owner, content))
            if last and (last.end.latest is None or valid.start.earliest < last.end.latest):
                raise ValueError("two periods that overlap: the first one is kept.")
            yield LinkRecord(
                key=key,
                kind=kind,
                origin=_partner(owner, content),
                destination=destination or _partner(item, content),
                valid=valid,
                title=_share(row),
                evidence=f"https://www.wikidata.org/wiki/{item}#{row['property']}",
            )
            last = valid
        except ValueError as error:
            yield Rejection(key, f"{name}: {error}")


def _partner(item, content):
    if item in content["codes"] or item in _REALMS:
        return _country(item, content)
    label = content["labels"].get(item)
    if not label:
        raise ValueError(f"{item} has no name in the languages read.")
    if item in content["media"]:
        return Partner(item, label, MEDIA)
    return Partner(item, label, PERSON if item in content["persons"] else ORGANIZATION)


def _country(item, content):
    """By its ISO code: several territories of the past can share the item of a country."""
    code, label = content["codes"].get(item) or _REALMS.get(item), content["labels"].get(item, item)
    if not code:
        raise ValueError(f"{label} is not a country with a code.")
    return Partner(item, label, "wikidata") if code in _WITHDRAWN else Partner(code, label)


def _life(item, content):
    """From its creation to its end. Unknown when Wikidata does not say when it started."""
    life = content["lives"].get(item, {})
    start, end = (
        _first(life, _CREATED, _PUBLISHED, _BORN),
        _first(life, _CLOSED, _ENDED, _DIED, last=True),
    )
    return _range(start or PartialDate.unknown(), end)


def _first(life, *names, last=False):
    for name in names:
        dates = []
        for time, precision in life.get(name, ()):
            try:
                dates.append(_date(time, precision, False))
            except ValueError:
                continue  # Too vague to be of any use.
        if dates:
            return dates[-1 if last else 0]
    return None


def _period(row, life, owner):
    """The dates of the statement, or at least within the lives of the owner and of what it owns."""
    start = _date(row["start"], row["startPrecision"], False) if "start" in row else None
    end = _date(row["end"], row["endPrecision"], False) if "end" in row else None
    ends = [one.end for one in (life, owner) if one.end.latest]
    until = min(ends, key=lambda bound: bound.latest, default=PartialDate.open())
    if start is None:
        start = PartialDate.unknown()
        firsts = [one.start.earliest for one in (life, owner) if one.start.earliest]
        latest = min(filter(None, (_CHECKED_ON, end and end.earliest, until.earliest)))
        if firsts and max(firsts) <= latest:
            start = PartialDate.between(max(firsts), latest)
    return _range(start, end) if end else TemporalRange(start, until)


def _range(start, end):
    if end is None:
        return TemporalRange(start, PartialDate.open())
    if start.earliest is None:
        return TemporalRange(start, _after(end, end))
    if end.latest < start.earliest:
        raise ValueError("it ends before it starts.")
    return TemporalRange(start, _after(start, end))


def _share(row):
    """« 24,5 % », or the parent company when there is no number."""
    if "share" in row and 0 < (share := Decimal(row["share"])) <= 1:
        return f"{(share * 100).quantize(Decimal('0.1')).normalize():f} %".replace(".", ",")
    return "société mère" if row["property"] == _PARENT else ""
