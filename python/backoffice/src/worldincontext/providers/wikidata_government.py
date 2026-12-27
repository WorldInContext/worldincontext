"""Who governs, from the query service of Wikidata."""

import hashlib
import json
import re
import time
from datetime import date
from itertools import batched

import requests
from data_bridge import DataProvider, DownloadError, Rejection
from django_temporal_core import PartialDate
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from worldincontext.government.records import EXECUTIVE, OfficeRecord

from .wikidata import WikidataProvider

_SERVICE = "https://query.wikidata.org/sparql"
_ENTITY = "http://www.wikidata.org/entity/"
_ITEM = re.compile(r"Q[1-9][0-9]*")
_LANGUAGES = ("fr", "mul", "en", "de")
_ATTEMPTS = 4
#: The Wikidata property of the codes of each scheme, and how to write them as we do. A code of
#: another length belongs to another level. To add a country, add its schemes.
PLACE_PROPERTIES = {
    "insee-commune": [("P374", r"(\w{5})")],
    "insee-departement": [("P2586", r"(\w{2,3})")],
    "insee-region": [("P2585", r"(\d{2})")],
    "de-ags": [("P439", r"(\d{8})"), ("P440", r"(\d{5})"), ("P1388", r"(\d{2})0{10}")],
    "us-fips": [("P774", r"(\d{2})-?(\d{5})"), ("P882", r"(\d{5})"), ("P5087", r"(\d{2})")],
}
#: Head of state, head of government. The second also gives governors and mayors.
_HEADS = {"P35": "head-of-state", "P6": EXECUTIVE}
_MINISTER = "Q83307"

#: The dates of a statement: with their precision, and whether an end exists without a date.
_DATES = """
  ?s wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank)
  OPTIONAL { ?s pqv:P580 [ wikibase:timeValue ?start ; wikibase:timePrecision ?startPrecision ] }
  OPTIONAL { ?s pqv:P582 [ wikibase:timeValue ?end ; wikibase:timePrecision ?endPrecision ] }
  OPTIONAL { ?s pq:P582 ?anyEnd }
  OPTIONAL { ?person wdt:P570 ?died }
"""


class WikidataGovernmentProvider(DataProvider):
    """Asks one question after the other, in batches, as Wikimedia wants.

    It identifies itself like ``WikidataProvider``, with ``DATA_BRIDGE_WIKIDATA_USER_AGENT``.
    """

    abstract = True
    site_url = "https://www.wikidata.org/"
    documentation_url = "https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service"
    publisher = "Wikidata"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = _SERVICE
    citation = "Wikidata, CC0 1.0"

    def _open(self):
        session = requests.Session()
        agent = WikidataProvider()._get_config_or_env("user_agent")
        session.headers["User-Agent"] = agent or "python-data-bridge"
        session.headers["Accept"] = "application/sparql-results+json"
        return session

    def _ask(self, session, query):
        """The rows of the answer, with the bare identifiers of the items."""
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                response = call_with_rate_limit(
                    lambda: session.post(_SERVICE, data={"query": query}, timeout=90),
                    attempts=5,
                    max_wait=300,
                    default_wait=60,
                )
                response.raise_for_status()
                rows = response.json()["results"]["bindings"]  # Cut short when it took too long.
                break
            except (requests.RequestException, ValueError, KeyError) as error:
                refused = getattr(getattr(error, "response", None), "status_code", 500) < 500
                if refused or attempt == _ATTEMPTS:
                    raise DownloadError(f"{_SERVICE}: {error}") from error
                time.sleep(5 * 2**attempt)
            except RateLimitError as error:
                raise DownloadError(f"{_SERVICE}: {error}") from error
        return [
            {name: cell["value"].removeprefix(_ENTITY) for name, cell in row.items()}
            for row in rows
        ]

    def _labels(self, items):
        """The label of each item, in the first of ``_LANGUAGES`` that it has.

        From the other service of Wikidata: names would take most of what this one allows.
        """
        found = WikidataProvider().ask(items, _LANGUAGES)
        return {
            item: next(labels[language] for language in _LANGUAGES if language in labels)
            for item, texts in found.items()
            if (labels := texts["labels"])
        }

    def _write(self, path, rows):
        """Keep what is needed, sorted, so that the same answers make the same file."""
        rows = {(row["scheme"], row["code"], row["statement"]): row for row in rows}
        items = {row[name] for row in rows.values() for name in ("person", "position", "place")}
        labels = self._labels(items - {""})
        for row in rows.values():
            for name in ("person", "position", "place"):
                row[f"{name}_label"] = labels.get(row[name], "")
        content = json.dumps(
            [rows[key] for key in sorted(rows)], ensure_ascii=False, sort_keys=True, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _row(row, scheme, code, role):
        # Nobody governs after death: it limits a term that has no end. It is not kept otherwise.
        forgotten = "" if "end" in row else row.get("died", "")
        return {
            "scheme": scheme,
            "code": code,
            "role": role,
            "statement": row["s"].removeprefix("statement/"),
            "place": row["place"],
            "person": row["person"],
            "position": row.get("position", ""),
            "start": row.get("start", ""),
            "start_precision": row.get("startPrecision", ""),
            "end": row.get("end", ""),
            "end_precision": row.get("endPrecision", ""),
            "has_ended": "anyEnd" in row,
            "ended_by": forgotten[:10] if re.match(r"\d{4}-", forgotten) else "",
        }

    def read(self, path):
        for row in json.loads(path.read_bytes()):
            key = f"{row['scheme']}/{row['code']}/{row['statement']}"
            person, label = row["person"], row["place_label"]
            if not row["person_label"]:
                yield Rejection(key, f"{person} ({label}) has no name in {', '.join(_LANGUAGES)}.")
                continue
            try:
                start = _date(row["start"], row["start_precision"])
                end = _date(row["end"], row["end_precision"])
            except ValueError as error:
                yield Rejection(key, f"{row['person_label']} ({label}): {error}")
                continue
            yield OfficeRecord(
                key=key,
                scheme=row["scheme"],
                code=row["code"],
                label=label,
                role=row["role"],
                person=row["person_label"],
                codes=(("wikidata", person),),
                start=start,
                end=end,
                has_ended=row["has_ended"],
                ended_by=date.fromisoformat(row["ended_by"]) if row["ended_by"] else None,
                seat=row["position"] if row["role"] == "government-member" else "",
                title=_sentence(row["position_label"]),
                evidence=self._evidence(row),
            )

    def _evidence(self, row):
        raise NotImplementedError


class WikidataHeadsProvider(WikidataGovernmentProvider):
    name = "wikidata_heads"
    display_name = "Wikidata, dirigeants"

    def fetch(self, dataset, path, *, items=(), schemes=()):
        """``items`` are the places known by their item, ``schemes`` those of the other codes."""
        rows = []
        with self._open() as session:
            for property_, role in _HEADS.items():
                select = "SELECT ?place ?code ?s ?person ?position"
                dates = " ?start ?startPrecision ?end ?endPrecision ?anyEnd ?died WHERE {"
                says = (
                    f" ?place p:{property_} ?s . ?s ps:{property_} ?person ."
                    f" OPTIONAL {{ ?s pq:P39 ?position }} {_DATES} }}"
                )
                known = sorted(item for item in set(items) if _ITEM.fullmatch(item))
                for batch in batched(known, 200):
                    values = f" VALUES ?place {{ {_values(batch)} }}"
                    for row in self._ask(session, select + dates + values + says):
                        if _ITEM.fullmatch(row["person"]):
                            rows.append(self._row(row, "wikidata", row["place"], role))
                if role != EXECUTIVE:
                    continue  # Only countries have a head of state.
                for scheme in schemes:
                    for code, form in PLACE_PROPERTIES[scheme]:
                        where = f" ?place wdt:{code} ?code ."
                        for row in self._ask(session, select + dates + where + says):
                            match = re.fullmatch(form, row["code"])
                            if match and _ITEM.fullmatch(row["person"]):
                                text = "".join(match.groups())
                                rows.append(self._row(row, scheme, text, role))
        return self._write(path, rows)

    def _evidence(self, row):
        property_ = next(name for name, role in _HEADS.items() if role == row["role"])
        return f"https://www.wikidata.org/wiki/{row['place']}#{property_}"


class WikidataMinistersProvider(WikidataGovernmentProvider):
    name = "wikidata_ministers"
    display_name = "Wikidata, ministres"

    def fetch(self, dataset, path, *, items=()):
        """``items`` are the countries and regions whose ministers are wanted."""
        wanted, rows = set(items), []
        with self._open() as session:
            answer = self._ask(
                session,
                "SELECT DISTINCT ?position ?place WHERE { "
                f"?position wdt:P279* wd:{_MINISTER} ; wdt:P1001 ?place . "
                # The head of the government is already known as such.
                "FILTER NOT EXISTS { ?place wdt:P1313|wdt:P1906 ?position } }",
            )
            places = {}
            for row in answer:
                if row["place"] in wanted:
                    places.setdefault(row["position"], []).append(row["place"])
            for batch in batched(sorted(places), 200):
                answer = self._ask(
                    session,
                    "SELECT ?position ?s ?person ?start ?startPrecision ?end ?endPrecision "
                    f"?anyEnd ?died WHERE {{ VALUES ?position {{ {_values(batch)} }} "
                    f"?s ps:P39 ?position . ?person p:P39 ?s . {_DATES} }}",
                )
                rows += [
                    self._row({**row, "place": place}, "wikidata", place, "government-member")
                    for row in answer
                    for place in places[row["position"]]
                ]
        return self._write(path, rows)

    def _evidence(self, row):
        return f"https://www.wikidata.org/wiki/{row['person']}#P39"


def _values(items):
    return " ".join(f"wd:{item}" for item in items)


def _sentence(text):
    return text[:1].upper() + text[1:]


def _date(text, precision):
    """The date of a time value of Wikidata, or None if there is none."""
    if not text:
        return None
    match = re.fullmatch(r"(-?\d+)-(\d\d)-(\d\d)T.*", text)
    if match is None or int(match[1]) < 1:
        raise ValueError(f"the date {text!r} cannot be used.")
    year, month, day = (int(part) for part in match.groups())
    if precision == "11":
        return PartialDate.day(date(year, month, day))
    if precision == "10":
        return PartialDate.month(year, month)
    if precision == "9":
        return PartialDate.year(year)
    if precision == "8":
        return PartialDate.decade(year - year % 10)
    raise ValueError(f"the date {text[:10]!r} is too imprecise.")
