"""The best known people and the steps of their lives, from Wikidata."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from itertools import batched

from data_bridge import Fact, Rejection
from django_biographies.loading import PersonFact, StepFact
from django_temporal_core import PartialDate, Precision, TemporalRange

from .wikidata_dates import JULIAN, in_julian, in_words, moment
from .wikidata_places import degrees
from .wikidata_query import LANGUAGES, WikidataQueryProvider, values_of

#: Number of Wikipedias that must have a page about a person, and about an award.
_PAGES, _AWARD_PAGES = 50, 20
_BATCH = 250
#: Nobody is said to be older than this without a date.
_LONGEST_LIFE = 115

SCIENCES, LETTERS, ARTS, MUSIC, STAGE, OTHER = (
    "sciences", "letters", "arts", "music", "stage", "other",
)  # fmt: skip
#: The domain of an occupation is the first one whose tree of classes has it. The trees of
#: Wikidata overlap: a philosopher is a scientist there, and a film director an artist.
_TREES = (
    (LETTERS, "Q4964182"),  # philosopher
    (LETTERS, "Q1234713"),  # theologian
    (LETTERS, "Q6430706"),  # critic
    (SCIENCES, "Q1734662"),  # cartographer
    (STAGE, "Q33999"),  # actor
    (STAGE, "Q2526255"),  # film director
    (STAGE, "Q5716684"),  # dancer
    (MUSIC, "Q639669"),  # musician
    (MUSIC, "Q36834"),  # composer
    (ARTS, "Q3391743"),  # visual artist
    (ARTS, "Q42973"),  # architect
    (SCIENCES, "Q901"),  # scientist
    (SCIENCES, "Q205375"),  # inventor
    (SCIENCES, "Q81096"),  # engineer
    (SCIENCES, "Q39631"),  # physician
    (LETTERS, "Q36180"),  # writer
)
#: The words of a description that stand for all the occupations of a domain.
_WORDS = {
    "scientist": {SCIENCES},
    "writer": {LETTERS},
    "author": {LETTERS},
    "artist": {ARTS},
    "musician": {MUSIC},
    "tenor": {MUSIC},
    "soprano": {MUSIC},
    "polymath": {SCIENCES, LETTERS, ARTS, MUSIC},
}
_BORN, _DIED = "P569", "P570"
_BIRTHPLACE, _DEATHPLACE = "P19", "P20"
#: The steps, by property.
_STEPS = {"P69": "study", "P108": "work", "P937": "work", "P551": "residence", "P166": "award"}
#: Their value is a place, not an organization.
_PLACES = {"P937", "P551"}
_START, _END, _MOMENT, _DEGREE, _SUBJECT = "P580", "P582", "P585", "P512", "P812"
_DATES = (_START, _END, _MOMENT)
_ITEM = re.compile(r"Q[1-9][0-9]*")
_UNKNOWN = PartialDate.unknown()
_DAY = timedelta(days=1)


class WikidataPeopleProvider(WikidataQueryProvider):
    """People by Wikidata item, and each step by its statement."""

    name = "wikidata_people"
    display_name = "Wikidata, personnalités"

    def fetch(self, dataset, path):
        with self._open() as session:
            people = {
                row["item"]: {"pages": int(row["pages"]), "dates": {}, "claims": {}, "steps": []}
                for row in self._ask(
                    session,
                    "SELECT ?item ?pages WHERE { ?item wikibase:sitelinks ?pages ."
                    " hint:Prior hint:rangeSafe true ."
                    f" FILTER(?pages >= {_PAGES}) ?item wdt:P31 wd:Q5 }}",
                )
            }
            for batch in batched(sorted(people), _BATCH):
                self._describe(session, batch, people)
            awards = self._known_awards(session, people)
            for person in people.values():
                person["steps"] = sorted(
                    (
                        one
                        for one in person["steps"]
                        if one["of"] != "P166" or one["value"] in awards
                    ),
                    key=lambda one: one["id"],
                )
            jobs = {job for person in people.values() for job in person["claims"].get("P106", ())}
            trees, words = self._occupations(session, sorted(jobs))
            places = self._places(session, people)
            linked = {
                value
                for person in people.values()
                for step in person["steps"]
                for value in (step["value"], *step.get(_DEGREE, ()), *step.get(_SUBJECT, ()))
            }
            linked |= set(people) | {one["in"] for one in places.values() if "in" in one}
            linked |= {
                place
                for person in people.values()
                for name in (_BIRTHPLACE, _DEATHPLACE)
                for place in person["claims"].get(name, ())
            }
            labels = {}
            for batch in batched(sorted(linked), 500):
                labels |= self._labels(session, batch)
        content = json.dumps(
            {"people": people, "trees": trees, "words": words, "places": places, "labels": labels},
            ensure_ascii=False,
            sort_keys=True,
            indent=0,
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _describe(self, session, batch, people):
        """Fill the dates, the claims, the descriptions and the steps of these people."""
        chosen = f"VALUES ?item {{ {values_of(batch)} }}"
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?property ?time ?precision ?calendar WHERE {{ {chosen}"
            f" VALUES (?p ?v ?property) {{ (p:{_BORN} psv:{_BORN} '{_BORN}')"
            f" (p:{_DIED} psv:{_DIED} '{_DIED}') }}"
            " ?item ?p ?s . ?s a wikibase:BestRank ; ?v [ wikibase:timeValue ?time ;"
            " wikibase:timePrecision ?precision ; wikibase:timeCalendarModel ?calendar ] }",
        ):
            dates = people[row["item"]]["dates"].setdefault(row["property"], [])
            # The service gives Gregorian days, even for a date written in the Julian calendar.
            dates.append([row["time"], row["precision"], row["calendar"] in JULIAN])
        # Some are dead since a day that nobody knows.
        for row in self._ask(
            session, f"SELECT DISTINCT ?item WHERE {{ {chosen} ?item p:{_DIED} [] }}"
        ):
            people[row["item"]]["is_dead"] = True
        for row in self._ask(
            session,
            f"SELECT DISTINCT ?item ?property ?value WHERE {{ {chosen} VALUES (?p ?property) {{"
            f" (wdt:P106 'P106') (wdt:{_BIRTHPLACE} '{_BIRTHPLACE}')"
            f" (wdt:{_DEATHPLACE} '{_DEATHPLACE}') }} ?item ?p ?value }}",
        ):
            if _ITEM.fullmatch(row["value"]):
                values = people[row["item"]]["claims"].setdefault(row["property"], [])
                values.append(row["value"])
        for row in self._ask(
            session,
            f"SELECT ?item ?text (LANG(?text) AS ?language) WHERE {{ {chosen}"
            " ?item schema:description ?text FILTER(LANG(?text) IN ('fr', 'en')) }",
        ):
            people[row["item"]][row["language"]] = row["text"]
        steps = {}
        properties = " ".join(f"(p:{name} ps:{name} '{name}')" for name in _STEPS)
        for row in self._ask(
            session,
            f"SELECT ?item ?s ?of ?value WHERE {{ {chosen}"
            f" VALUES (?p ?v ?of) {{ {properties} }} ?item ?p ?s . ?s ?v ?value"
            " MINUS { ?s wikibase:rank wikibase:DeprecatedRank } }",
        ):
            if _ITEM.fullmatch(row["value"]):
                key = row["s"].rsplit("/", 1)[-1]
                steps[key] = {"id": key, "of": row["of"], "value": row["value"]}
                people[row["item"]]["steps"].append(steps[key])
        dates = " ".join(f"(pqv:{name} '{name}')" for name in _DATES)
        known = " ".join(f"p:{name}" for name in _STEPS)
        for row in self._ask(
            session,
            f"SELECT ?s ?name ?time ?precision WHERE {{ {chosen} VALUES ?p {{ {known} }}"
            f" VALUES (?q ?name) {{ {dates} }} ?item ?p ?s . ?s ?q [ wikibase:timeValue ?time ;"
            " wikibase:timePrecision ?precision ] }",
        ):
            if step := steps.get(row["s"].rsplit("/", 1)[-1]):
                step.setdefault(row["name"], []).append([row["time"], row["precision"]])
        for row in self._ask(
            session,
            f"SELECT ?s ?name ?value WHERE {{ {chosen} VALUES (?q ?name) {{"
            f" (pq:{_DEGREE} '{_DEGREE}') (pq:{_SUBJECT} '{_SUBJECT}') }}"
            " ?item p:P69 ?s . ?s ?q ?value }",
        ):
            step = steps.get(row["s"].rsplit("/", 1)[-1])
            if step and _ITEM.fullmatch(row["value"]):
                step.setdefault(row["name"], []).append(row["value"])
        # The service answers in any order.
        for item in batch:
            for values in (*people[item]["dates"].values(), *people[item]["claims"].values()):
                values.sort()
            for step in people[item]["steps"]:
                for name in (*_DATES, _DEGREE, _SUBJECT):
                    if name in step:
                        step[name].sort()

    def _known_awards(self, session, people):
        """Those that many Wikipedias describe: some people have hundreds of others."""
        awards = {
            step["value"]
            for person in people.values()
            for step in person["steps"]
            if step["of"] == "P166"
        }
        return {
            row["item"]
            for batch in batched(sorted(awards), 500)
            for row in self._ask(
                session,
                f"SELECT ?item WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                f" ?item wikibase:sitelinks ?pages FILTER(?pages >= {_AWARD_PAGES}) }}",
            )
        }

    def _occupations(self, session, jobs):
        """The domain of each occupation that has one, and its names in English."""
        found, names = defaultdict(set), defaultdict(set)
        roots = values_of(root for _, root in _TREES)
        for batch in batched(jobs, 200):
            chosen = f"VALUES ?item {{ {values_of(batch)} }}"
            for row in self._ask(
                session,
                f"SELECT DISTINCT ?item ?root WHERE {{ {chosen} VALUES ?root {{ {roots} }}"
                " ?item wdt:P279* ?root }",
            ):
                found[row["item"]].add(row["root"])
            for row in self._ask(
                session,
                f"SELECT ?item ?name WHERE {{ {chosen} ?item rdfs:label|skos:altLabel ?name"
                " FILTER(LANG(?name) = 'en') }",
            ):
                names[row["item"]].add(_plain(row["name"]))
        trees = {
            job: next(domain for domain, root in _TREES if root in found[job]) for job in found
        }
        return trees, {job: sorted(given) for job, given in names.items()}

    def _places(self, session, people):
        """The point of each place, or of the town of each organization, with its item."""
        towns = {
            place
            for person in people.values()
            for name in (_BIRTHPLACE, _DEATHPLACE)
            for place in person["claims"].get(name, ())
        }
        organizations = set()
        for person in people.values():
            for step in person["steps"]:
                if step["of"] in _PLACES:
                    towns.add(step["value"])
                elif step["of"] != "P166":
                    organizations.add(step["value"])
        places = {}
        seats = defaultdict(set)
        for batch in batched(sorted(organizations), 500):
            for row in self._ask(
                session,
                f"SELECT ?item ?seat ?inside WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                " OPTIONAL { ?item wdt:P159 ?seat } OPTIONAL { ?item wdt:P131 ?inside } }",
            ):
                # The first one that is known, always the same.
                if town := row.get("seat") or row.get("inside"):
                    if _ITEM.fullmatch(town):
                        seats[row["item"]].add(("seat" not in row, town))
        for item, known in seats.items():
            places[item] = {"in": min(known)[1]}
            towns.add(places[item]["in"])
        points = {}
        for batch in batched(sorted(towns | organizations), 500):
            for row in self._ask(
                session,
                f"SELECT ?item ?point WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                " ?item wdt:P625 ?point }",
            ):
                points[row["item"]] = min(row["point"], points.get(row["item"], row["point"]))
        for item in towns | organizations:
            if point := points.get(item) or points.get(places.get(item, {}).get("in")):
                places.setdefault(item, {})["point"] = point
        return places

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels, places = content["labels"], content["places"]
        for item, known in content["people"].items():
            name = labels.get(item)
            if not name:
                yield Rejection(item, f"No name in {', '.join(LANGUAGES)}.")
                continue
            try:
                valid = _life(known)
            except ValueError as error:
                yield Rejection(item, f"{name}: {error}")
                continue
            born, died = known["dates"].get(_BORN), known["dates"].get(_DIED)
            yield Fact(
                item,
                PersonFact(
                    code=item,
                    name=name[:300],
                    description=known.get("fr", "")[:300],
                    domains=_domains(known, content["trees"], content["words"]),
                    valid=valid,
                    born=_words(born),
                    died=_words(died),
                    url=f"https://www.wikidata.org/wiki/{item}",
                    renown=known["pages"],
                ),
            )
            yield from _ends(item, known, labels, places)
            steps = [(step, labels.get(step["value"])) for step in known["steps"]]
            employers = {
                (*_when(step), labels.get(places.get(step["value"], {}).get("in")))
                for step, _ in steps
                if step["of"] == "P108"
            }
            for step, label in steps:
                # The town of a work that is already told, with the same dates.
                if step["of"] == "P937" and (*_when(step), label) in employers:
                    continue
                # Where someone lives is nobody's business while they are alive.
                if step["of"] == "P551" and not known.get("is_dead"):
                    continue
                if not label:
                    yield Rejection(f"{item}/{step['id']}", f"{name}: a step has no name.")
                    continue
                yield Fact(f"{item}/{step['id']}", _step(item, step, label, labels, places))


def _plain(text):
    return re.sub(r"[^a-z]+", " ", text.lower()).strip()


def _domains(known, trees, words):
    """What made the person known, by the short description in English.

    The list of occupations has everything that someone ever did: Hitler is a painter there, and
    every president a writer. It is only used for those that have no description.
    """
    jobs = known["claims"].get("P106", ())
    if "en" not in known:
        kept = {trees[job] for job in jobs if job in trees}
    else:
        text = f" {_plain(known['en'])} "
        general = {
            domain for word, domains in _WORDS.items() if f" {word} " in text for domain in domains
        }
        kept = {
            trees[job]
            for job in jobs
            if job in trees
            and (
                trees[job] in general
                or any(f" {name} " in text for name in words.get(job, ()) if len(name) > 2)
            )
        }
    return tuple(sorted(kept)) or (OTHER,)


def _oldest(dates):
    return min(dates, key=lambda given: (given[0], -int(given[1])))


def _words(dates):
    try:
        return in_words(*_oldest(dates)[:2]) if dates else ""
    except ValueError:
        return ""


def _moment(dates):
    """The first of these dates. None if there is none, or if it is not known."""
    if not dates:
        return None
    given = _oldest(dates)
    try:
        return moment(*given[:2])
    except ValueError:
        return None


def _is_ancient(dates):
    return bool(dates) and _oldest(dates)[0].startswith("-")


def _life(known):
    """From the birth to the death, as well as they are known."""
    born, died = known["dates"].get(_BORN), known["dates"].get(_DIED)
    start, end = _moment(born), _moment(died)
    if _is_ancient(died):
        raise ValueError("dead before the year 1, which is not supported yet.")
    if start is None and end is None and not _is_ancient(born):
        raise ValueError("neither the birth nor the death is dated.")
    longest = timedelta(days=366 * _LONGEST_LIFE)
    if end is None:
        if start is None:
            raise ValueError("the death is not dated, and the birth is before the year 1.")
        if known.get("is_dead") or start.latest + longest < date.today():
            end = PartialDate.between(start.earliest + _DAY, start.latest + longest)
        else:
            end = PartialDate.open()
    elif end.precision == Precision.DAY:
        end = PartialDate.day(end.latest + _DAY)
    if start is None:
        start = (
            PartialDate.open()
            if _is_ancient(born)
            else PartialDate.between(
                max(date(1, 1, 1), _before(end.earliest, longest)), end.earliest
            )
        )
    return TemporalRange(start, end)


def _before(day, length):
    return day - length if day.toordinal() > length.days else date.min


def _ends(item, known, labels, places):
    """The birth and the death, as steps, when something is known of them."""
    for kind, dates, place in (("birth", _BORN, _BIRTHPLACE), ("death", _DIED, _DEATHPLACE)):
        when = _moment(known["dates"].get(dates))
        where = known["claims"].get(place, [None])[0]
        if when is None and where not in labels:
            continue
        latitude, longitude = degrees(places.get(where, {}).get("point"))
        yield Fact(
            f"{item}/{kind}",
            StepFact(
                person=item,
                kind=kind,
                detail=_usual(known["dates"].get(dates)),
                valid=_instant(when),
                location=labels.get(where, "")[:300],
                latitude=latitude,
                longitude=longitude,
                url=f"https://www.wikidata.org/wiki/{item}#{dates}",
            ),
        )


def _usual(dates):
    """The day that the history books give, when it is one of the Julian calendar."""
    if not dates:
        return ""
    time, precision, is_julian = _oldest(dates)
    if not is_julian or precision != "11" or time.startswith("-"):
        return ""
    day = in_julian(date.fromisoformat(time[:10]))
    return day and f"{day} dans le calendrier julien"


def _instant(when):
    if when is None:
        return TemporalRange(_UNKNOWN, _UNKNOWN)
    if when.precision == Precision.DAY:
        return TemporalRange(when, PartialDate.day(when.latest + _DAY))
    return TemporalRange(when, PartialDate.between(when.earliest + _DAY, when.latest + _DAY))


def _step(person, step, label, labels, places):
    of, value = step["of"], step["value"]
    place = places.get(value, {}) if of != "P166" else {}
    latitude, longitude = degrees(place.get("point"))
    details = [labels[one] for name in (_DEGREE, _SUBJECT) for one in step.get(name, ())
               if one in labels]  # fmt: skip
    return StepFact(
        person=person,
        kind=_STEPS[of],
        title="" if of in _PLACES else (label[:1].upper() + label[1:])[:300],
        detail=", ".join(details),
        valid=_period(step),
        location=(label if of in _PLACES else labels.get(place.get("in"), ""))[:300],
        latitude=latitude,
        longitude=longitude,
        url=f"https://www.wikidata.org/wiki/{person}#{of}",
    )


def _when(step):
    return tuple(str(step.get(name)) for name in _DATES)


def _period(step):
    """Nothing is guessed: an end that is not written is not known, even for what goes on."""
    start, end = _moment(step.get(_START)), _moment(step.get(_END))
    if start is None and end is None:
        return _instant(_moment(step.get(_MOMENT)))
    if end and end.precision == Precision.DAY:
        end = PartialDate.day(end.latest + _DAY)
    if start and end and end.latest <= start.earliest:
        end = None  # A mistake, or the same year: only the start is kept.
    return TemporalRange(start or _UNKNOWN, end or _UNKNOWN)
