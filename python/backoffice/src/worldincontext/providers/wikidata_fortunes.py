"""The estimated fortunes of well-known persons, and their companies, from Wikidata."""

import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import batched

from data_bridge import Rejection
from django_temporal_core import TemporalRange

from worldincontext.links.records import FORTUNE, FOUNDED, LEADS, OWNS, LinkRecord

from .wikidata_media import _BATCH, WikidataMediaProvider, _country, _life, _partner, _period
from .wikidata_query import values_of

#: In dollars. Below, almost nobody has an estimate.
_LEAST = 10**9
#: The number of Wikipedias that must have a page about a person: others are not public figures.
_PAGES = 5
_FIRST_YEAR = 1980
#: What ties a person to a company, and whether the statement is on the page of the person.
_TIES = {
    "P127": (OWNS, False),
    "P1830": (OWNS, True),
    "P112": (FOUNDED, False),
    "P169": (LEADS, False),
    "P488": (LEADS, False),
}
_TITLES = {"P169": "direction générale", "P488": "présidence"}
#: Items in one question. The rest is asked by ``_BATCH``.
_PEOPLE, _CLASSES = 60, 60
_ITEM = "https://www.wikidata.org/wiki/"


class WikidataFortunesProvider(WikidataMediaProvider):
    """Written by volunteers. Only the estimates that give their own source and their date."""

    name = "wikidata_fortunes"
    display_name = "Wikidata, fortunes"

    def fetch(self, dataset, path, *, people=()):
        """``people`` are read too, for their companies, even without an estimate here."""
        with self._open() as session:
            worth = self._worth(session)
            people = sorted({*people, *(row["item"] for row in worth)})
            ties = [
                {"property": name, **row}
                for name, (_, is_on_person) in _TIES.items()
                for batch in batched(people, _PEOPLE)
                for row in self._ties(session, batch, name, is_on_person)
            ]
            kept = self._organizations(session, {row["organization"] for row in ties})
            ties = [row for row in ties if row["organization"] in kept]
            nations = self._nations(session, {row["item"] for row in worth})
            items = sorted({*people, *kept, *(country for _, country in nations)})
            content = {
                "worth": worth,
                "ties": sorted(ties, key=lambda row: sorted(row.items())),
                "nations": nations,
                "persons": people,
                "media": {},
                "codes": self._described(session, {country for _, country in nations}, "P298"),
                "lives": self._lives(session, sorted({*people, *kept})),
                "labels": {},
            }
            for batch in batched(items, _BATCH):
                content["labels"] |= self._labels(session, batch)
        text = json.dumps(content, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(text)
        return hashlib.sha256(text).hexdigest()

    def _worth(self, session):
        rows = self._ask(
            session,
            "SELECT ?item ?amount ?time (MIN(STR(?url)) AS ?page) (MAX(?best) AS ?isBest) WHERE {"
            " ?item p:P2218 ?s ; wdt:P31 wd:Q5 ; wikibase:sitelinks ?pages ."
            " ?s psv:P2218 [ wikibase:quantityAmount ?amount ; wikibase:quantityUnit wd:Q4917 ] ;"
            " pqv:P585 [ wikibase:timeValue ?time ; wikibase:timePrecision ?precision ] ;"
            " wikibase:rank ?rank ; prov:wasDerivedFrom ?reference ."
            f" FILTER(?amount >= {_LEAST} && ?pages >= {_PAGES} && ?precision >= 9"
            " && ?rank != wikibase:DeprecatedRank)"
            " BIND(IF(?rank = wikibase:PreferredRank, 1, 0) AS ?best)"
            " OPTIONAL { ?reference pr:P854 ?url } } GROUP BY ?item ?s ?amount ?time",
        )
        return sorted(rows, key=lambda row: sorted(row.items()))

    def _ties(self, session, people, name, is_on_person):
        side = (
            f"?person p:{name} ?s . ?s ps:{name} ?organization ."
            if is_on_person
            else f"?s ps:{name} ?person . ?organization p:{name} ?s ."
        )
        return self._ask(
            session,
            "SELECT DISTINCT ?person ?organization ?best ?start ?startPrecision ?end"
            f" ?endPrecision WHERE {{ VALUES ?person {{ {values_of(people)} }} {side}"
            " ?s wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank)"
            # The fortune of somebody unknown can also be the page of a shell company.
            " ?organization wikibase:sitelinks ?pages . FILTER(?pages > 0)"
            " BIND(EXISTS { ?s a wikibase:BestRank } AS ?best)"
            " OPTIONAL { ?s pqv:P580 [ wikibase:timeValue ?start ;"
            " wikibase:timePrecision ?startPrecision ] }"
            " OPTIONAL { ?s pqv:P582 [ wikibase:timeValue ?end ;"
            " wikibase:timePrecision ?endPrecision ] } }",
        )

    def _organizations(self, session, items):
        """Neither houses, nor boats, nor works of art: they say where somebody lives."""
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
                f"SELECT ?class WHERE {{ VALUES ?class {{ {values_of(batch)} }}"
                " FILTER EXISTS { ?class wdt:P279* wd:Q43229 } }"
            )
            for row in self._ask(session, query):
                found |= classes[row["class"]]
        return found

    def _nations(self, session, people):
        """The present citizenships: a country that is no more has no fortunes today."""
        found = set()
        for batch in batched(sorted(people), _BATCH):
            query = (
                f"SELECT DISTINCT ?item ?country WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                " ?item p:P27 ?s . ?s a wikibase:BestRank ; ps:P27 ?country ."
                " FILTER NOT EXISTS { ?s pq:P582 ?until }"
                " FILTER NOT EXISTS { ?country wdt:P576 ?end } }"
            )
            found |= {(row["item"], row["country"]) for row in self._ask(session, query)}
        return sorted(found)

    def read(self, path):
        content = json.loads(path.read_bytes())
        yield from _fortunes(content)
        ties = defaultdict(list)
        for row in content["ties"]:
            kind, _ = _TIES[row["property"]]
            # Two pages can say who owns a company, but leading it has two different meanings.
            role = row["property"] if kind == LEADS else ""
            ties[row["person"], row["organization"], kind, role].append(row)
        for (person, organization, kind, role), rows in sorted(ties.items()):
            yield from _tied(person, organization, kind, role, rows, content)


def _fortunes(content):
    nations = defaultdict(list)
    for item, country in content["nations"]:
        nations[item].append(country)
    years = {}
    for row in sorted(content["worth"], key=lambda row: (row["time"], row["isBest"])):
        years[row["item"], row["time"].split("-")[0]] = row  # The last one of each year.
    for (item, year), row in years.items():
        name, key = content["labels"].get(item, item), f"{item}/{year}"
        died = _life(item, content).end.latest
        if not year.isdecimal() or not _FIRST_YEAR <= int(year) <= date.today().year:
            yield Rejection(key, f"{name}: {year} is not a year of an estimate.")
            continue
        if died and died < date(int(year), 1, 1):
            yield Rejection(key, f"{name}: an estimate of {year}, after their death.")
            continue
        if not nations[item]:
            yield Rejection(key, f"{name}: no present citizenship.")
        for country in nations[item]:
            try:
                yield LinkRecord(
                    key=f"{key}/{country}",
                    kind=FORTUNE,
                    origin=_country(country, content),
                    destination=_partner(item, content),
                    valid=TemporalRange.whole_year(int(year)),
                    value=int(Decimal(row["amount"])),
                    evidence=_evidence(row.get("page", ""), f"{_ITEM}{item}#P2218"),
                )
            except ValueError as error:
                yield Rejection(f"{key}/{country}", f"{name}: {error}")


def _evidence(page, otherwise):
    return page if page.startswith(("http://", "https://")) and len(page) <= 500 else otherwise


def _tied(person, organization, kind, role, rows, content):
    name = " → ".join(content["labels"].get(one, one) for one in (person, organization))
    key = "/".join(filter(None, (person, organization, kind, role)))
    # A company has its founders for ever, whatever the day of the statement.
    dated = [row for row in rows if "start" in row or "end" in row] if kind != FOUNDED else []
    current = [row for row in rows if row["best"] == "true"]
    if not (dated or current):
        yield Rejection(key, f"{name}: not anymore, without a date.")
    last = None
    for row in sorted(dated or current[:1], key=lambda row: row.get("start", "")):
        its_key = f"{key}/{row.get('start', '?')[:10]}" if dated else key
        try:
            lives = _life(organization, content), _life(person, content)
            valid = lives[0] if kind == FOUNDED else _period(row, *lives)
            if last and (last.end.latest is None or valid.start.earliest < last.end.latest):
                continue  # The same period, from another page.
            is_on_person = _TIES[row["property"]][1]
            yield LinkRecord(
                key=its_key,
                kind=kind,
                origin=_partner(person, content),
                destination=_partner(organization, content),
                valid=valid,
                code=role,
                title=_TITLES.get(role, ""),
                evidence=f"{_ITEM}{person if is_on_person else organization}#{row['property']}",
            )
            last = valid
        except ValueError as error:
            yield Rejection(its_key, f"{name}: {error}")
