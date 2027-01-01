"""The laureates of the Nobel Prizes, from the Nobel Foundation."""

import hashlib
import json
import re
from datetime import date, timedelta
from itertools import batched

from data_bridge import Fact, Rejection
from django_biographies.loading import PersonFact, StepFact
from django_temporal_core import PartialDate, Precision, TemporalRange
from providerkit.kit.retry import call_with_rate_limit

from .lives import end_of_life, written
from .wikidata_dates import instant
from .wikidata_people import LETTERS, OTHER, SCIENCES
from .wikidata_places import degrees
from .wikidata_query import WikidataQueryProvider

_SERVICE = "https://api.nobelprize.org/2.1/laureates"
_TERMS = (
    "https://www.nobelprize.org/about/terms-of-use-for-api-nobelprize-org-and-data-nobelprize-org/"
)
#: By category: the domain, and the name of the prize in French, the same as on Wikidata.
_PRIZES = {
    "Physics": (SCIENCES, "Prix Nobel de physique"),
    "Chemistry": (SCIENCES, "Prix Nobel de chimie"),
    "Physiology or Medicine": (SCIENCES, "Prix Nobel de physiologie ou médecine"),
    "Literature": (LETTERS, "Prix Nobel de littérature"),
    "Peace": (OTHER, "Prix Nobel de la paix"),
    "Economic Sciences": (
        SCIENCES,
        "Prix de la Banque de Suède en sciences économiques en mémoire d'Alfred Nobel",
    ),
}
_ITEM = re.compile(r"https://www\.wikidata\.org/wiki/(Q[1-9][0-9]*)")
#: Nobody is said to be older than this without a date.
_LONGEST_LIFE = timedelta(days=366 * 115)


class NobelProvider(WikidataQueryProvider):
    """People by Wikidata item, that the Foundation gives for each of them.

    It writes in English and in the Nordic languages: Wikidata gives the French names of the
    people and of the towns, by the items that the Foundation links to.
    """

    name = "nobel"
    display_name = "Fondation Nobel, lauréats"
    site_url = "https://www.nobelprize.org/"
    documentation_url = "https://www.nobelprize.org/about/developer-zone-2/"
    publisher = "Fondation Nobel"
    license = "CC0 1.0"
    license_url = _TERMS
    dataset_url = _SERVICE
    citation = "Nobel Prize Outreach, CC0 1.0, https://www.nobelprize.org/"

    def fetch(self, dataset, path):
        with self._open() as session:
            session.headers["Accept"] = "application/json"
            laureates, total = [], 1
            while len(laureates) < total:
                answer = self._page(session, len(laureates))
                total = answer["meta"]["count"]
                if not answer["laureates"]:
                    raise ValueError(f"{len(laureates)} laureates out of {total}.")
                laureates += answer["laureates"]
            # Organizations have no life.
            people = [_kept(one) for one in laureates if "orgName" not in one]
            items = {item for one in people for item in _items(one)}
            session.headers["Accept"] = "application/sparql-results+json"
            labels = {}
            for batch in batched(sorted(items), 500):
                labels |= self._labels(session, batch)
        content = json.dumps(
            {"people": people, "labels": labels}, ensure_ascii=False, sort_keys=True, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _page(self, session, offset):
        response = call_with_rate_limit(
            lambda: session.get(
                _SERVICE, params={"limit": 500, "offset": offset, "sort": "asc"}, timeout=60
            ),
            attempts=5,
            max_wait=300,
            default_wait=30,
        )
        response.raise_for_status()
        return response.json()

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels = content["labels"]
        for one in content["people"]:
            item = one["item"]
            if not item:
                yield Rejection(one["id"], f"{one['name']}: not linked to Wikidata.")
                continue
            prizes = [prize for prize in one["prizes"] if prize["category"] in _PRIZES]
            born, died = written(one["birth"]["date"]), written(one["death"]["date"])
            if prizes and (life := _life(born, died, prizes)):
                yield Fact(
                    item,
                    PersonFact(
                        code=item,
                        name=labels.get(item, one["name"]),
                        description=", ".join(
                            f"{_PRIZES[prize['category']][1]} {prize['year']}" for prize in prizes
                        )[:300],
                        domains=tuple(sorted({_PRIZES[prize["category"]][0] for prize in prizes})),
                        valid=life,
                        born=one["birth"]["date"][:4],
                        died=one["death"]["date"][:4],
                        url=one["url"],
                    ),
                )
            for kind, when in (("birth", born), ("death", died)):
                place = one[kind]["place"]
                # Less than that could hide a source that knows more.
                if when and when.precision == Precision.DAY and place:
                    yield Fact(
                        f"{item}/{kind}",
                        StepFact(
                            person=item,
                            kind=kind,
                            valid=instant(when),
                            url=one["url"],
                            **_located(place, labels),
                        ),
                    )
            for prize in prizes:
                yield from _won(item, prize, labels)


def _kept(one):
    """What is used of a laureate: the rest would be a change for nothing."""

    def place(known):
        town = known.get("cityNow") or {}
        found = _ITEM.match((town.get("sameAs") or [""])[0])
        name = town.get("en") or (known.get("city") or {}).get("en")
        if not name:
            return None
        return {
            "item": found[1] if found else None,
            "name": name,
            "point": [town["latitude"], town["longitude"]] if town.get("latitude") else None,
        }

    def moment(known):
        return {
            "date": (known or {}).get("date") or "",
            "place": place((known or {}).get("place") or {}),
        }

    page = next((link["href"] for link in one["links"] if link["rel"] == "external"), "")
    return {
        "id": one["id"],
        "item": (one.get("wikidata") or {}).get("id"),
        "name": (one.get("knownName") or one["fullName"])["en"],
        "url": page,
        "birth": moment(one.get("birth")),
        "death": moment(one.get("death")),
        "prizes": [
            {
                "category": prize["category"]["en"],
                "year": prize["awardYear"],
                "date": prize.get("dateAwarded") or prize["awardYear"],
                "declined": prize.get("prizeStatus") == "declined",
                "why": (prize.get("motivation") or {}).get("en", ""),
                "url": next(
                    (link["href"] for link in prize["links"] if link["rel"] == "external"), page
                ),
                "at": [
                    {"name": _named(given), "place": place(given)}
                    for given in prize.get("affiliations", ())
                    if _named(given)
                ],
            }
            for prize in one["nobelPrizes"]
        ],
    }


def _named(organization):
    return ((organization.get("name") or organization.get("nameNow")) or {}).get("en", "")


def _items(one):
    places = [one["birth"]["place"], one["death"]["place"]]
    places += [at["place"] for prize in one["prizes"] for at in prize["at"]]
    return {item for item in (one["item"], *(place["item"] for place in places if place)) if item}


def _life(born, died, prizes):
    """From the birth to the death. None if nobody says when the birth was."""
    if born is None:
        return None
    if died is None:
        # Some are dead without a date: they are not for ever on the map.
        last = born.latest + _LONGEST_LIFE
        if last > date.today():
            return TemporalRange(born, PartialDate.open())
        return TemporalRange(born, PartialDate.between(written(prizes[-1]["date"]).latest, last))
    return TemporalRange(born, end_of_life(died))


def _located(place, labels):
    if not place:
        return {}
    latitude, longitude = (
        degrees("Point({1} {0})".format(*place["point"])) if place["point"] else (None, None)
    )
    return {
        "location": (labels.get(place["item"]) or place["name"])[:300],
        "latitude": latitude,
        "longitude": longitude,
    }


def _won(item, prize, labels):
    """The prize, and where the laureate worked when it was awarded."""
    when = written(prize["date"])
    key = f"{item}/{prize['category']}/{prize['year']}"
    why = prize["why"].strip('"“” ')
    yield Fact(
        key,
        StepFact(
            person=item,
            kind="award",
            title=_PRIZES[prize["category"]][1],
            detail=". ".join(
                part
                for part in (
                    # Some are only given the year after.
                    ""
                    if prize["date"].startswith(prize["year"])
                    else f"Prix de l’année {prize['year']}",
                    "Prix refusé" if prize["declined"] else "",
                    f"Motif, en anglais : {why}" if why else "",
                )
                if part
            ),
            valid=instant(when),
            url=prize["url"],
        ),
    )
    for position, at in enumerate(prize["at"]):
        yield Fact(
            f"{key}/{position}",
            StepFact(
                person=item,
                kind="work",
                title=at["name"][:300],
                detail=f"Au moment du prix Nobel de {prize['year']}",
                # The day of the prize is all that is known.
                valid=instant(when),
                url=prize["url"],
                **_located(at["place"], labels),
            ),
        )
