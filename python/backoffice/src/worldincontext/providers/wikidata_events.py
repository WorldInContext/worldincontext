"""Wars, revolutions, treaties, and the battles that show where the wars were, from Wikidata."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from itertools import batched

from data_bridge import Fact, Rejection
from django_events.loading import EventFact
from django_temporal_core import PartialDate, Precision, TemporalRange, julian_to_gregorian

from .wikidata_query import LANGUAGES, WikidataQueryProvider, values_of

WAR, REVOLUTION, TREATY, FIGHT = "war", "revolution", "treaty", "fight"
WIKIDATA = "wikidata"
_WAR = "Q198"
#: Classes of each category, and the number of Wikipedias that must have a page about an event.
#: Every fight with a point is kept: together, they show where a war was. When an item is of
#: several categories, the first one is kept.
_KINDS = {
    REVOLUTION: (("Q10931",), 15),
    WAR: ((_WAR,), 20),
    TREATY: (("Q131569",), 20),
    FIGHT: (("Q178561", "Q188055"), 0),  # Battles and sieges.
}
_ITEM = re.compile(r"Q[1-9][0-9]*")
_BATCH = 500
#: How many levels to climb from a battle to its campaign, then to its war.
_LEVELS = 5
_START, _END, _ON, _CREATED, _PUBLISHED = "P580", "P582", "P585", "P571", "P577"
_LOCATION, _COUNTRY, _INSIDE, _SIGNED_AT = "P276", "P17", "P131", "P1071"
_PARTICIPANT, _DEATHS, _PART_OF, _POINT = "P710", "P1120", "P361", "P625"
#: A mark in the middle of one of these would say nothing: the world, continents and oceans.
_TOO_LARGE = frozenset(
    "Q2 Q16502 Q46 Q48 Q15 Q49 Q18 Q51 Q538 Q3960 Q55643 Q828 Q5401 Q27611 Q97 Q98 Q1239 "
    "Q788 Q37686 Q7204 Q27381 Q132959 Q4412 Q27433 Q27407 Q27394".split()
)
#: Without an end, an older war is one whose end is missing, not one that goes on.
_CAN_GO_ON_SINCE = 1945
_JULIAN = "http://www.wikidata.org/entity/Q1985786"
#: Participants written in a remark: a world war has more than fifty.
_LISTED = 12


class WikidataEventsProvider(WikidataQueryProvider):
    """The best known events of history, by Wikidata item.

    Volunteers write it: a war without a battle here can have had many.
    """

    name = "wikidata_events"
    display_name = "Wikidata, événements"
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
            kinds = {}
            for kind, (classes, pages) in _KINDS.items():
                for class_ in classes:
                    found = self._instances(session, class_, pages, located=kind == FIGHT)
                    kinds |= {item: kind for item in found if item not in kinds}
            wars = self._instances(session, _WAR)
            fights = [item for item, kind in kinds.items() if kind == FIGHT]
            parents = self._parents(session, fights, wars)
            # A little known war is kept when there is a battle to show where it was.
            for item in {war for found in parents.values() for war in found}:
                kinds.setdefault(item, WAR)
            others = [item for item, kind in kinds.items() if kind != FIGHT]
            parents |= self._parents(session, others, wars)
            events = {
                item: {"kind": kind, "part_of": parents.get(item, []), "dates": {}, "claims": {}}
                for item, kind in kinds.items()
            }
            for batch in batched(sorted(events), _BATCH):
                self._describe(session, batch, events)
            linked = {
                value
                for event in events.values()
                for property_, values in event["claims"].items()
                if property_ != _DEATHS
                for value in values
            }
            labels = {}
            for batch in batched(sorted(linked | set(events)), _BATCH):
                labels |= self._labels(session, batch)
        content = json.dumps(
            {"events": events, "labels": labels}, ensure_ascii=False, sort_keys=True, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _instances(self, session, class_, pages=0, *, located=False):
        """The items of a class, with the number of Wikipedias that have a page about each."""
        # One class at a time: the service gives up on several together.
        point = f"?item wdt:{_POINT} ?point ." if located else ""
        rows = self._ask(
            session,
            f"SELECT DISTINCT ?item ?pages WHERE {{ ?item wdt:P31/wdt:P279* wd:{class_} ;"
            f" wikibase:sitelinks ?pages . {point} FILTER(?pages >= {pages}) }}",
        )
        return {row["item"]: int(row["pages"]) for row in rows}

    def _parents(self, session, items, wars):
        """The nearest wars that each item is a part of, the best known first."""
        above, wanted = {}, set(items)
        for _ in range(_LEVELS):
            found = defaultdict(set)
            for batch in batched(sorted(wanted), _BATCH):
                for row in self._ask(
                    session,
                    f"SELECT ?item ?whole WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                    f" ?item wdt:{_PART_OF} ?whole }}",
                ):
                    if _ITEM.fullmatch(row["whole"]):
                        found[row["item"]].add(row["whole"])
            above |= {item: found.get(item, set()) for item in wanted}
            wanted = {
                whole for wholes in found.values() for whole in wholes if whole not in wars
            } - set(above)
            if not wanted:
                break
        parents = {}
        for item in items:
            level, seen = above.get(item, set()), {item}
            for _ in range(_LEVELS):
                if nearest := (level & wars.keys()) - {item}:
                    parents[item] = sorted(nearest, key=lambda war: (-wars[war], war))
                    break
                seen |= level
                level = {whole for one in level for whole in above.get(one, ())} - seen
        return parents

    def _describe(self, session, items, events):
        """Fill the dates and the claims of these events, from their best statements."""
        dates = " ".join(
            f"(p:{name} psv:{name} '{name}')" for name in (_START, _END, _ON, _CREATED, _PUBLISHED)
        )
        for row in self._ask(
            session,
            "SELECT DISTINCT ?item ?property ?time ?precision ?calendar WHERE {"
            f" VALUES ?item {{ {values_of(items)} }} VALUES (?p ?v ?property) {{ {dates} }}"
            " ?item ?p ?s . ?s a wikibase:BestRank ; ?v [ wikibase:timeValue ?time ;"
            " wikibase:timePrecision ?precision ; wikibase:timeCalendarModel ?calendar ] }",
        ):
            events[row["item"]]["dates"].setdefault(row["property"], []).append(
                # The service gives Gregorian days, even for a date written in the Julian calendar.
                [row["time"], row["precision"], row["calendar"] in (_JULIAN, "Q1985786")]
            )
        claims = " ".join(
            f"(wdt:{name} '{name}')"
            for name in (_LOCATION, _COUNTRY, _INSIDE, _SIGNED_AT, _PARTICIPANT, _DEATHS, _POINT)
        )
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?property ?value WHERE {{ VALUES ?item {{ {values_of(items)} }}"
            f" VALUES (?p ?property) {{ {claims} }} ?item ?p ?value }}",
        ):
            value = row["value"]
            if row["property"] == _POINT:
                events[row["item"]]["has_point"] = True
            elif row["property"] == _DEATHS or _ITEM.fullmatch(value):
                events[row["item"]]["claims"].setdefault(row["property"], []).append(value)
        # The service answers in any order.
        for item in items:
            for values in (*events[item]["dates"].values(), *events[item]["claims"].values()):
                values.sort()

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels = content["labels"]
        for item, event in content["events"].items():
            title = labels.get(item)
            if not title:
                yield Rejection(item, f"No name in {', '.join(LANGUAGES)}.")
                continue
            try:
                yield Fact(item, _fact(item, title, event, labels))
            except ValueError as error:
                yield Rejection(item, f"{title}: {error}")


def _fact(item, title, event, labels):
    claims, own_point = event["claims"], event.get("has_point")
    where = next(
        (claims[name] for name in (_LOCATION, _SIGNED_AT, _INSIDE, _COUNTRY) if name in claims), []
    )
    if event["kind"] == FIGHT or own_point and event["kind"] == TREATY:
        places = [item]  # Its own point, more precise than the town or the country.
    else:
        places = [place for place in where if place not in _TOO_LARGE]
    deaths = sorted({int(float(value)) for value in claims.get(_DEATHS, []) if _is_count(value)})
    valid, julian = _period(event)
    return EventFact(
        category=event["kind"],
        code=item,
        part_of=tuple(event["part_of"]),
        title=(title[:1].upper() + title[1:])[:300],
        valid=valid,
        location=", ".join(labels[place] for place in where if place in labels),
        places=tuple((WIKIDATA, place) for place in places),
        deaths=deaths[0] if len(deaths) == 1 else None,
        citation=f"https://www.wikidata.org/wiki/{item}",
        note=" ".join(
            [
                # For a revolution, Wikidata names a few people rather than the sides.
                *(
                    _participants(claims.get(_PARTICIPANT, []), labels)
                    if event["kind"] != REVOLUTION
                    else ()
                ),
                *_estimates(deaths),
                *julian,
            ]
        ),
    )


def _is_count(value):
    return re.fullmatch(r"\d+(\.0+)?", value) and float(value) > 0


def _participants(items, labels):
    names = [labels[item] for item in items if item in labels]
    if names:
        more = f" et {len(names) - _LISTED} autres" if len(names) > _LISTED else ""
        yield f"Participants : {', '.join(names[:_LISTED])}{more}."


def _estimates(deaths):
    if len(deaths) > 1:
        low, high = (f"{value:,}".replace(",", " ") for value in (deaths[0], deaths[-1]))
        yield f"Les estimations vont de {low} à {high} morts."


def _period(event):
    """When it happened, and a remark if the usual date is one of the Julian calendar."""
    dates = event["dates"]
    if event["kind"] == TREATY:
        # The day of the signature, not how long it was in force.
        start = end = next(
            (dates[name][:1] for name in (_ON, _CREATED, _PUBLISHED, _START) if name in dates), []
        )
    else:
        start = dates.get(_START) or dates.get(_ON) or []
        end = dates.get(_END) or []
        if not end:
            # The day of a war is often only its first one, although it went on.
            certain = _START not in dates or event["kind"] == FIGHT
            end = [day for day in dates.get(_ON, []) if certain or _is_later(day, start[0])]
    if not start:
        raise ValueError("no date.")
    first, last = _date(*start[0]), _date(*end[-1]) if end else None
    if last is None:
        if event["kind"] == FIGHT or first.earliest.year < _CAN_GO_ON_SINCE:
            raise ValueError("no end.")
        return TemporalRange(first, PartialDate.unknown()), []
    return TemporalRange(first, _after(first, last)), _julian([start[0], end[-1]])


def _is_later(day, start):
    try:
        return _date(*day).earliest > _date(*start).latest
    except ValueError:
        return False


def _date(text, precision, julian):
    match = re.fullmatch(r"(-?\d+)-(\d\d)-(\d\d)T.*", text)
    if match is None:
        raise ValueError("the date is not known.")
    year, month, day = (int(part) for part in match.groups())
    if year < 1:
        raise ValueError("before the year 1, which is not supported yet.")
    if precision == "11":
        return PartialDate.day(date(year, month, day))
    if precision == "10":
        return PartialDate.month(year, month)
    if precision == "9":
        return PartialDate.year(year)
    raise ValueError(f"the date is too imprecise, around {year}.")


def _after(first, last):
    """The first day after an event, that lasts at least one day."""
    one = timedelta(days=1)
    if last.precision == Precision.DAY:
        return PartialDate.day(last.latest + one)
    return PartialDate.between(max(last.earliest, first.earliest) + one, last.latest + one)


def _julian(dates):
    days = [
        _in_julian(date.fromisoformat(text[:10]))
        for text, precision, julian in dates
        if julian and precision == "11"
    ]
    if all(days) and days:
        written = " au ".join(dict.fromkeys(days))
        start = "du" if len(set(days)) > 1 else "le"
        yield f"Dans le calendrier julien, alors en usage : {start} {written}."


def _in_julian(day):
    """`25 octobre 1415` for 3 November 1415 of the Gregorian calendar."""
    for late in range(-2, 14):  # Days between the two calendars, from the year 1 to 2099.
        written = day - timedelta(days=late)
        if julian_to_gregorian(written.year, written.month, written.day) == day:
            number = "1er" if written.day == 1 else written.day
            return f"{number} {_MONTHS[written.month - 1]} {written.year}"
    return ""  # A 29 February that only the Julian calendar has.


_MONTHS = (
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"
).split()
