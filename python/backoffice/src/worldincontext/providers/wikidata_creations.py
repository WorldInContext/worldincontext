"""The best known discoveries and works, with their authors, from Wikidata."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from itertools import batched

from data_bridge import Fact, Rejection
from django_biographies.loading import CreationFact
from django_temporal_core import PartialDate, TemporalRange

from .wikidata_dates import (
    JULIAN,
    instant,
    is_ancient,
    oldest_in_words,
    oldest_moment,
)
from .wikidata_people import ARTS, LETTERS, MUSIC, SCIENCES, STAGE
from .wikidata_places import degrees
from .wikidata_query import LANGUAGES, WikidataQueryProvider, values_of

#: Number of Wikipedias that must have a page about it. There are fewer discoveries than films.
_PAGES = 30
_DISCOVERY_PAGES = 20
_BATCH = 250
_DISCOVERER = "P61"
#: The domain of a creation is the first one whose classes have it, and whose properties name an
#: author: a film is also an artwork there, and its composer is not its author.
_DOMAINS = (
    (STAGE, ("P57", "P170"), ("Q11424", "Q5398426", "Q15416")),  # film, series, programme
    # Musical work, release, album, single.
    (MUSIC, ("P86", "P175"), ("Q2188189", "Q2031291", "Q482994", "Q134556")),
    # Literary work, written work, comics.
    (LETTERS, ("P50", "P170"), ("Q7725634", "Q47461344", "Q1004")),
    (ARTS, ("P170", "P84"), ("Q4502142", "Q838948", "Q811979")),  # artwork, structure
)
#: A piece of software and a website are written works there.
_NOT_WORKS = ("Q7397", "Q35127")
_NOT_WORK = "other"
_IMAGINARY = "Q95074"
_AUTHORS = ("P57", "P170", "P86", "P175", "P50", "P84")
#: The places, from the one to prefer, and what each of them says.
_PLACES = {
    SCIENCES: (("P189", "made"), ("P495", "country")),
    ARTS: (("P276", "kept"), ("P195", "kept"), ("P1071", "made"), ("P495", "country")),
}
_OTHER_PLACES = (("P1071", "made"), ("P495", "country"))
_CLASS, _INSIDE, _MOVEMENT, _POINT = "P31", "P131", "P135", "P625"
_CLAIMS = (_CLASS, _INSIDE, _MOVEMENT, _POINT, "P189", "P495", "P276", "P195", "P1071")
#: Made, published, discovered, or first shown.
_DATES = ("P571", "P577", "P575", "P580", "P1191")
_ITEM = re.compile(r"Q[1-9][0-9]*")
_MOST_AUTHORS = 20


class WikidataCreationsProvider(WikidataQueryProvider):
    """Creations by Wikidata item.

    Lands, celestial bodies and archaeological finds are left out: they were there before.
    """

    name = "wikidata_creations"
    display_name = "Wikidata, découvertes et œuvres"

    def fetch(self, dataset, path):
        with self._open() as session:
            creations = {}
            for name in (*_AUTHORS, _DISCOVERER):
                self._find(session, name, creations)
            for batch in batched(sorted(creations), _BATCH):
                self._describe(session, batch, creations)
            classes = {
                one for known in creations.values() for one in known["claims"].get(_CLASS, ())
            }
            domains = self._classes(session, sorted(classes))
            creations = {
                item: known
                for item, known in creations.items()
                if _place_in(known, domains) is not None
            }
            self._keep_real_authors(session, creations)
            places = self._points(session, creations)
            museums = self._museums(session, creations)
            linked = set(creations) | {
                value
                for known in creations.values()
                for name, values in (*known["claims"].items(), *known["authors"].items())
                if name not in (_CLASS, _POINT)
                for value in values
            }
            linked |= {whole for _, *wholes in places.values() for whole in wholes}
            linked |= set(museums.values())
            labels = {}
            # An unknown author has an address in place of an item.
            for batch in batched(sorted(one for one in linked if _ITEM.fullmatch(one)), 500):
                labels |= self._labels(session, batch)
        content = json.dumps(
            {
                "creations": creations,
                "domains": domains,
                "places": places,
                "museums": museums,
                "labels": labels,
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=0,
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _find(self, session, name, creations):
        """Add what has an author by this property."""
        others = ""
        if name == _DISCOVERER:
            # A place, a find kept in a museum, a celestial body, an archaeological find or a
            # fossil.
            others = (
                " MINUS { ?item wdt:P625 ?point } MINUS { ?item wdt:P195 ?collection }"
                " MINUS { ?item wdt:P31/wdt:P279* wd:Q6999 }"
                " MINUS { ?item wdt:P31/wdt:P279* wd:Q10855061 }"
                " MINUS { ?item wdt:P31/wdt:P279* wd:Q40614 }"
            )
        least = _DISCOVERY_PAGES if name == _DISCOVERER else _PAGES
        for row in self._ask(
            session,
            "SELECT ?item ?pages ?author WHERE { ?item wikibase:sitelinks ?pages ."
            f" hint:Prior hint:rangeSafe true . FILTER(?pages >= {least})"
            f" ?item wdt:{name} ?author{others} }}",
        ):
            known = creations.setdefault(
                row["item"],
                {"pages": int(row["pages"]), "authors": {}, "claims": {}, "dates": []},
            )
            known["authors"].setdefault(name, []).append(row["author"])

    def _describe(self, session, batch, creations):
        chosen = f"VALUES ?item {{ {values_of(batch)} }}"
        names = " ".join(f"(wdt:{name} '{name}')" for name in _CLAIMS)
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?property ?value WHERE {{ {chosen}"
            f" VALUES (?p ?property) {{ {names} }} ?item ?p ?value }}",
        ):
            if row["property"] == _POINT or _ITEM.fullmatch(row["value"]):
                claims = creations[row["item"]]["claims"]
                claims.setdefault(row["property"], []).append(row["value"])
        names = " ".join(f"(p:{name} psv:{name})" for name in _DATES)
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?time ?precision ?calendar WHERE {{ {chosen}"
            f" VALUES (?p ?v) {{ {names} }} ?item ?p ?s . ?s a wikibase:BestRank ;"
            " ?v [ wikibase:timeValue ?time ; wikibase:timePrecision ?precision ;"
            " wikibase:timeCalendarModel ?calendar ] }",
        ):
            creations[row["item"]]["dates"].append(
                [row["time"], row["precision"], row["calendar"] in JULIAN]
            )
        for row in self._ask(
            session,
            f"SELECT ?item ?text WHERE {{ {chosen} ?item schema:description ?text"
            " FILTER(LANG(?text) = 'fr') }",
        ):
            creations[row["item"]]["fr"] = row["text"]
        # The service answers in any order.
        for item in batch:
            known = creations[item]
            for values in (known["dates"], *known["claims"].values(), *known["authors"].values()):
                values.sort()

    def _keep_real_authors(self, session, creations):
        """Remove the characters that are said to have made something in their story."""
        authors = {
            one
            for known in creations.values()
            for values in known["authors"].values()
            for one in values
            if _ITEM.fullmatch(one)
        }
        imaginary = {
            row["item"]
            for batch in batched(sorted(authors), 500)
            for row in self._ask(
                session,
                f"SELECT DISTINCT ?item WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                f" ?item wdt:P31/wdt:P279* wd:{_IMAGINARY}"
                # A legend may have lived: Homer is real enough.
                " MINUS { ?item wdt:P31 wd:Q5 } }",
            )
        }
        for known in creations.values():
            known["authors"] = {
                name: [one for one in values if one not in imaginary]
                for name, values in known["authors"].items()
            }

    def _classes(self, session, classes):
        """The domains that each class belongs to."""
        roots = {root: domain for domain, _, found in _DOMAINS for root in found}
        roots |= dict.fromkeys(_NOT_WORKS, _NOT_WORK)
        domains = defaultdict(set)
        for batch in batched(classes, 200):
            for row in self._ask(
                session,
                f"SELECT DISTINCT ?item ?root WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                f" VALUES ?root {{ {values_of(roots)} }} ?item wdt:P279* ?root }}",
            ):
                domains[row["item"]].add(roots[row["root"]])
        return {one: sorted(found) for one, found in domains.items()}

    def _points(self, session, creations):
        """The point of each place, or of what it is a part of: a room is in a museum."""
        names = {name for places in (*_PLACES.values(), _OTHER_PLACES) for name, _ in places}
        places = {
            value
            for known in creations.values()
            for name in names
            for value in known["claims"].get(name, ())
        }
        points, parts = {}, {}
        for batch in batched(sorted(places), 500):
            chosen = f"VALUES ?item {{ {values_of(batch)} }}"
            for row in self._ask(
                session, f"SELECT ?item ?point WHERE {{ {chosen} ?item wdt:P625 ?point }}"
            ):
                points[row["item"]] = min(row["point"], points.get(row["item"], row["point"]))
            for row in self._ask(
                session,
                f"SELECT ?item ?part ?point WHERE {{ {chosen}"
                " ?item wdt:P361|wdt:P276|wdt:P159|wdt:P131 ?part . ?part wdt:P625 ?point }",
            ):
                found = [row["point"], row["part"]]
                parts[row["item"]] = min(found, parts.get(row["item"], found))
        return parts | {item: [point] for item, point in points.items()}

    def _museums(self, session, creations):
        """The museum of each place that is one, or that is in one: a room, a department."""
        places = {
            value
            for known in creations.values()
            for name, kind in _PLACES[ARTS]
            if kind == "kept"
            for value in known["claims"].get(name, ())
        }
        wholes = defaultdict(set)
        for batch in batched(sorted(places), 100):
            for row in self._ask(
                session,
                f"SELECT DISTINCT ?item ?whole WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                " ?item (wdt:P361|wdt:P276)* ?whole }",
            ):
                wholes[row["item"]].add(row["whole"])
        museums = set()
        every = {one for found in wholes.values() for one in found if _ITEM.fullmatch(one)}
        for batch in batched(sorted(every), 100):
            museums |= {
                row["museum"]
                for row in self._ask(
                    session,
                    f"SELECT DISTINCT ?museum WHERE {{ VALUES ?museum {{ {values_of(batch)} }}"
                    " ?museum wdt:P31/wdt:P279* wd:Q33506 }",
                )
            }
        return {
            item: item if item in museums else min(found, key=lambda one: (len(one), one))
            for item, whole in wholes.items()
            if (found := whole & museums)
        }

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels, places, museums = content["labels"], content["places"], content["museums"]
        for item, known in content["creations"].items():
            name = labels.get(item)
            if not name:
                yield Rejection(item, f"No name in {', '.join(LANGUAGES)}.")
                continue
            domain, properties = _place_in(known, content["domains"])
            # Each one once, in the order of the properties.
            authors = dict.fromkeys(
                one for of in properties for one in known["authors"].get(of, ()) if one in labels
            )
            kind, location, spot = _where(known["claims"], domain, labels, places, museums)
            latitude, longitude = degrees(spot)
            dates = known["dates"]
            yield Fact(
                item,
                CreationFact(
                    code=item,
                    name=(name[:1].upper() + name[1:])[:300],
                    domain=domain,
                    description=known.get("fr", "")[:300],
                    authors=tuple((one, labels[one]) for one in authors)[:_MOST_AUTHORS],
                    movement=", ".join(
                        labels[one] for one in known["claims"].get(_MOVEMENT, ()) if one in labels
                    )[:300],
                    made=oldest_in_words(dates),
                    valid=_made(dates),
                    place_kind=kind,
                    location=location[:300],
                    latitude=latitude,
                    longitude=longitude,
                    url=f"https://www.wikidata.org/wiki/{item}",
                    renown=known["pages"],
                ),
            )


def _place_in(known, domains):
    """The domain of a creation, and the properties that name its authors. None if it has none."""
    found = {domain for one in known["claims"].get(_CLASS, ()) for domain in domains.get(one, ())}
    for domain, properties, _ in _DOMAINS:
        if (
            _NOT_WORK not in found
            and domain in found
            and any(name in known["authors"] for name in properties)
        ):
            return domain, properties
    return (SCIENCES, (_DISCOVERER,)) if _DISCOVERER in known["authors"] else None


def _made(dates):
    if is_ancient(dates):
        # It was there on every day of the map.
        return TemporalRange(PartialDate.open(), PartialDate.day(date(1, 1, 1)))
    return instant(oldest_moment(dates))


def _where(claims, domain, labels, places, museums):
    """What is known of a place, its name and its point."""
    if domain == ARTS and _POINT in claims:
        inside = next((labels[one] for one in claims.get(_INSIDE, ()) if one in labels), "")
        return "site", inside, claims[_POINT][0]
    for name, kind in _PLACES.get(domain, _OTHER_PLACES):
        for one in claims.get(name, ()):
            if one in labels and one in places:
                point, *wholes = places[one]
                if kind == "kept":
                    # The collection can know the museum.
                    known = (museums.get(part) for part in (one, *claims.get("P195", ())))
                    wholes = [museum for museum in known if museum][:1] or wholes
                names = dict.fromkeys(labels[part] for part in (one, *wholes) if part in labels)
                return kind, ", ".join(names), point
    return "", "", None
