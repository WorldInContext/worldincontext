"""The world heritage and the best known protected monuments, from Wikidata."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from itertools import batched

from data_bridge import Fact, Rejection
from django_heritage.loading import SiteFact
from django_heritage.models import Start
from django_temporal_core import PartialDate, TemporalRange

from .wikidata_dates import in_words, moment
from .wikidata_places import degrees
from .wikidata_query import LANGUAGES, WikidataQueryProvider, values_of

WORLD, MONUMENT = "world-heritage", "monument"
_WORLD_HERITAGE = "Q9259"
#: Buildings and other works of architecture, and archaeological sites. Without them, protected
#: towns, parks and ships would be among the monuments.
_CLASSES = ("Q811979", "Q839954")
#: Number of Wikipedias that must have a page about a monument.
_PAGES = 10
_BATCH = 500
#: A protection given to more items than this is asked about alone: the service would give up.
_COMMON = 20_000
_TOGETHER = 150
_ITEM = re.compile(r"Q[1-9][0-9]*")
#: The number of a whole site, such as 707 or 707bis. 707bis-001 is one of its parts.
_NUMBER = re.compile(r"(\d+) ?(?:bis|ter|quater|quinquies)?", re.IGNORECASE)
_KIND, _INSIDE, _COUNTRY, _POINT, _CRITERION = "P31", "P131", "P17", "P625", "P2614"
_CULTURAL = {"(i)", "(ii)", "(iii)", "(iv)", "(v)", "(vi)"}
_NATURAL = {"(vii)", "(viii)", "(ix)", "(x)"}
#: Natures that say nothing: every item here is one.
_VAGUE = frozenset("Q9259 Q4989906 Q811979 Q41176 Q2319498 Q210272 Q358 Q15661340".split())
_FIRST_LIST = date(1978, 1, 1)


class WikidataHeritageProvider(WikidataQueryProvider):
    """Sites by their number at the UNESCO, and monuments by Wikidata item."""

    name = "wikidata_heritage"
    display_name = "Wikidata, patrimoine"
    site_url = "https://www.wikidata.org/"
    documentation_url = "https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service"
    publisher = "Wikidata"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = "https://query.wikidata.org/sparql"
    citation = "Wikidata, CC0 1.0"

    def fetch(self, dataset, path):
        with self._open() as session:
            world = self._world(session)
            monuments = self._monuments(session)
            pages = monuments | {item: count for item, count in world.values()}
            items = {
                item: {"pages": count, "dates": {}, "claims": {}, "protections": []}
                for item, count in pages.items()
            }
            for batch in batched(sorted(items), _BATCH):
                self._describe(session, batch, items)
            linked = {
                value
                for item in items.values()
                for name, values in item["claims"].items()
                if name != _POINT
                for value in values
            } | {given[0] for item in items.values() for given in item["protections"]}
            labels = {}
            for batch in batched(sorted(linked | set(items)), _BATCH):
                labels |= self._labels(session, batch)
        content = json.dumps(
            {
                "world": {number: item for number, (item, _) in world.items()},
                "monuments": sorted(monuments),
                "items": items,
                "labels": labels,
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=0,
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _world(self, session):
        """The item of each site of the world heritage, by number, with its number of pages."""
        found = defaultdict(dict)
        for row in self._ask(
            session,
            "SELECT ?item ?number ?pages ?start ?end WHERE { ?item wdt:P757 ?number ;"
            " wikibase:sitelinks ?pages . OPTIONAL { ?item p:P1435 ?s ."
            f" ?s ps:P1435 wd:{_WORLD_HERITAGE} OPTIONAL {{ ?s pq:P580 ?start }}"
            " OPTIONAL { ?s pq:P582 ?end } } }",
        ):
            if number := _NUMBER.fullmatch(row["number"]):
                # Several items can have the same number, such as a palace and the site around it.
                # The one on the list has a date, no end, and the oldest one is the whole site.
                rank = (
                    "start" not in row,
                    "end" in row,
                    row.get("start", ""),
                    -int(row["pages"]),
                    row["item"],
                )
                found[number[1]][rank] = (row["item"], int(row["pages"]))
        return {number: ranked[min(ranked)] for number, ranked in found.items()}

    def _monuments(self, session):
        """The best known protected works of architecture, with their number of pages."""
        protections = {
            row["protection"]: int(row["items"])
            for row in self._ask(
                session,
                "SELECT ?protection (COUNT(*) AS ?items) WHERE { ?item wdt:P1435 ?protection }"
                " GROUP BY ?protection",
            )
            if _ITEM.fullmatch(row["protection"])
        }
        common = [name for name, items in protections.items() if items > _COMMON]
        others = sorted(protections.keys() - set(common))
        pages = {}
        for batch in [*([name] for name in sorted(common)), *batched(others, _TOGETHER)]:
            for row in self._ask(
                session,
                f"SELECT DISTINCT ?item ?pages WHERE {{ VALUES ?p {{ {values_of(batch)} }}"
                " ?item wdt:P1435 ?p ; wikibase:sitelinks ?pages"
                f" FILTER(?pages >= {_PAGES}) }}",
            ):
                pages[row["item"]] = int(row["pages"])
        # Climbing the classes of each item is too slow for the service: it gives them all once.
        wanted = {
            row["class"]
            for root in _CLASSES
            for row in self._ask(
                session, f"SELECT DISTINCT ?class WHERE {{ ?class wdt:P279* wd:{root} }}"
            )
        }
        return {
            row["item"]: pages[row["item"]]
            for batch in batched(sorted(pages), _BATCH)
            for row in self._ask(
                session,
                f"SELECT ?item ?class WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                f" ?item wdt:{_KIND} ?class }}",
            )
            if row["class"] in wanted
        }

    def _describe(self, session, batch, items):
        """Fill the dates, the claims and the protections of these items."""
        chosen = f"VALUES ?item {{ {values_of(batch)} }}"
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?property ?time ?precision WHERE {{ {chosen}"
            " VALUES (?p ?v ?property) { (p:P571 psv:P571 'built') (p:P576 psv:P576 'gone') }"
            " ?item ?p ?s . ?s a wikibase:BestRank ; ?v [ wikibase:timeValue ?time ;"
            " wikibase:timePrecision ?precision ] }",
        ):
            dates = items[row["item"]]["dates"]
            dates.setdefault(row["property"], []).append([row["time"], row["precision"]])
        claims = " ".join(
            f"(wdt:{name} '{name}')" for name in (_KIND, _INSIDE, _COUNTRY, _POINT, _CRITERION)
        )
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?property ?value WHERE {{ {chosen}"
            f" VALUES (?p ?property) {{ {claims} }} ?item ?p ?value }}",
        ):
            if row["property"] == _POINT or _ITEM.fullmatch(row["value"]):
                values = items[row["item"]]["claims"].setdefault(row["property"], [])
                values.append(row["value"])
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?protection ?start ?startp ?end ?endp WHERE {{ {chosen}"
            " ?item p:P1435 ?s . ?s ps:P1435 ?protection ."
            " MINUS { ?s wikibase:rank wikibase:DeprecatedRank }"
            " OPTIONAL { ?s pqv:P580 [ wikibase:timeValue ?start ;"
            " wikibase:timePrecision ?startp ] }"
            " OPTIONAL { ?s pqv:P582 [ wikibase:timeValue ?end ;"
            " wikibase:timePrecision ?endp ] } }",
        ):
            if _ITEM.fullmatch(row["protection"]):
                items[row["item"]]["protections"].append(
                    [
                        row["protection"],
                        [row["start"], row["startp"]] if "startp" in row else None,
                        [row["end"], row["endp"]] if "endp" in row else None,
                    ]
                )
        # The service answers in any order.
        for item in batch:
            for values in (*items[item]["dates"].values(), *items[item]["claims"].values()):
                values.sort()
            items[item]["protections"].sort(key=str)

    def read(self, path):
        content = json.loads(path.read_bytes())
        items, labels = content["items"], content["labels"]
        latest = max(
            (
                start[0][:4]
                for item in content["world"].values()
                for start in [_listing(items[item])[0]]
                if start
            ),
            default=str(_FIRST_LIST.year),
        )
        undated = PartialDate.between(_FIRST_LIST, date(int(latest), 12, 31))
        natures = Counter(
            nature for item in items.values() for nature in item["claims"].get(_KIND, [])
        )
        listed = [
            *((WORLD, number, item) for number, item in content["world"].items()),
            *((MONUMENT, item, item) for item in content["monuments"]),
        ]
        for kind, code, item in listed:
            key, name = f"{kind}/{code}", labels.get(item)
            if not name:
                yield Rejection(key, f"No name in {', '.join(LANGUAGES)}: {item}.")
                continue
            try:
                known = items[item]
                valid, starts_when = (
                    (_inscription(known, undated), Start.LISTED)
                    if kind == WORLD
                    else _existence(known)
                )
                nature = (
                    _criteria(known, labels) if kind == WORLD else _nature(known, labels, natures)
                )
                yield Fact(
                    key, _fact(kind, code, item, name, known, labels, valid, starts_when, nature)
                )
            except ValueError as error:
                yield Rejection(key, f"{name}: {error}")


def _fact(kind, code, item, name, known, labels, valid, starts_when, nature):
    latitude, longitude = degrees(known["claims"].get(_POINT, [None])[0])
    built = known["dates"].get("built")
    return SiteFact(
        kind=kind,
        code=code,
        name=(name[:1].upper() + name[1:])[:300],
        valid=valid,
        starts_when=str(starts_when),
        nature=nature[:200],
        location=_location(known["claims"], labels)[:300],
        latitude=latitude,
        longitude=longitude,
        built=in_words(*_oldest(built)) if built else "",
        protections=tuple(
            sorted(
                {
                    (labels[given], in_words(*start) if start else "")
                    for given, start, end in known["protections"]
                    if end is None and given in labels
                }
            )
        ),
        url=f"https://www.wikidata.org/wiki/{item}",
        renown=known["pages"],
    )


def _listing(known):
    """The start and the end of its inscription on the world heritage list, if they are known."""
    found = [
        # A date before the first list is a mistake: the inscription stays, without its date.
        (start if start and start[0] >= _FIRST_LIST.isoformat() else None, end)
        for given, start, end in known["protections"]
        if given == _WORLD_HERITAGE
    ]
    return min(
        found,
        key=lambda dates: (dates[0] is None, dates[1] is not None, str(dates)),
        default=(None, None),
    )


def _inscription(known, undated):
    start, end = _listing(known)
    return TemporalRange(
        moment(*start) if start else undated, moment(*end) if end else PartialDate.open()
    )


def _existence(known):
    """When it stood, and whether that is since its construction or only since its protection."""
    gone = known["dates"].get("gone")
    end = moment(*gone[0]) if gone else PartialDate.open()
    if end is None:
        raise ValueError("destroyed before the year 1, which is not supported yet.")
    if built := known["dates"].get("built"):
        # What was there before the year 1 is there from the first day of the map.
        return TemporalRange(moment(*_oldest(built)) or PartialDate.open(), end), Start.BUILT
    if starts := [start for _, start, _ in known["protections"] if start]:
        return TemporalRange(moment(*_oldest(starts)), end), Start.LISTED
    raise ValueError("neither its construction nor its protection has a date.")


def _oldest(dates):
    return min(dates, key=lambda given: (int(re.match(r"-?\d+", given[0])[0]), given))


def _location(claims, labels):
    """The town if there is only one, and the countries of today."""
    towns = claims.get(_INSIDE, [])
    places = [*(towns if len(towns) == 1 else ()), *claims.get(_COUNTRY, [])]
    return ", ".join(dict.fromkeys(labels[place] for place in places if place in labels))


def _criteria(known, labels):
    criteria = {labels.get(one) for one in known["claims"].get(_CRITERION, [])}
    match bool(criteria & _CULTURAL), bool(criteria & _NATURAL):
        case True, True:
            return "Site culturel et naturel"
        case True, False:
            return "Site culturel"
        case False, True:
            return "Site naturel"
    return ""


def _nature(known, labels, natures):
    """What it is, in the two most usual words."""
    words = [one for one in known["claims"].get(_KIND, []) if one in labels and one not in _VAGUE]
    words.sort(key=lambda one: (-natures[one], one))
    text = ", ".join(dict.fromkeys(labels[one] for one in words[:2]))
    return text[:1].upper() + text[1:]
