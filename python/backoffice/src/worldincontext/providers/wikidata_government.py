"""Who governs, from the query service of Wikidata."""

import hashlib
import json
import re
from datetime import date
from itertools import batched

from data_bridge import Rejection
from django_temporal_core import PartialDate

from worldincontext.politics.government.records import EXECUTIVE, OfficeRecord

from .assemblee import CHAMBER
from .wikidata_query import WikidataQueryProvider, values_of

_ITEM = re.compile(r"Q[1-9][0-9]*")
_LANGUAGES = ("fr", "mul", "en", "de")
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
  OPTIONAL { ?person wdt:P4123 ?deputy }
"""
#: Fills ``?xLabel`` for each ``?x`` that is selected. An item without a label gives its number.
_LABELS = f'SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{",".join(_LANGUAGES)}" }}'


class WikidataGovernmentProvider(WikidataQueryProvider):
    """Who holds an office, and when."""

    abstract = True

    def _write(self, path, rows):
        """Keep what is needed, sorted, so that the same answers make the same file."""
        rows = {(row["scheme"], row["code"], row["statement"]): row for row in rows}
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
            **_named(row, "place"),
            **_named(row, "person"),
            **_named(row, "position"),
            "start": row.get("start", ""),
            "start_precision": row.get("startPrecision", ""),
            "end": row.get("end", ""),
            "end_precision": row.get("endPrecision", ""),
            "has_ended": "anyEnd" in row,
            "ended_by": forgotten[:10] if re.match(r"\d{4}-", forgotten) else "",
            # The number of the person in the files of the National Assembly of France.
            "deputy": row.get("deputy", ""),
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
                codes=_codes(person, row["deputy"]),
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
                select = (
                    "SELECT ?place ?placeLabel ?code ?s ?person ?personLabel "
                    "?position ?positionLabel"
                )
                dates = " ?start ?startPrecision ?end ?endPrecision ?anyEnd ?died ?deputy WHERE {"
                says = (
                    f" ?place p:{property_} ?s . ?s ps:{property_} ?person ."
                    f" OPTIONAL {{ ?s pq:P39 ?position }} {_DATES} {_LABELS} }}"
                )
                known = sorted(item for item in set(items) if _ITEM.fullmatch(item))
                for batch in batched(known, 200):
                    values = f" VALUES ?place {{ {values_of(batch)} }}"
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
                "SELECT DISTINCT ?position ?positionLabel ?place ?placeLabel WHERE { "
                f"?position wdt:P279* wd:{_MINISTER} ; wdt:P1001 ?place . "
                # The head of the government is already known as such.
                f"FILTER NOT EXISTS {{ ?place wdt:P1313|wdt:P1906 ?position }} {_LABELS} }}",
            )
            places = {}
            for row in answer:
                if row["place"] in wanted:
                    places.setdefault(row["position"], []).append(row)
            for batch in batched(sorted(places), 200):
                answer = self._ask(
                    session,
                    "SELECT ?position ?s ?person ?personLabel "
                    "?start ?startPrecision ?end ?endPrecision "
                    f"?anyEnd ?died ?deputy WHERE {{ VALUES ?position {{ {values_of(batch)} }} "
                    f"?s ps:P39 ?position . ?person p:P39 ?s . {_DATES} {_LABELS} }}",
                )
                rows += [
                    self._row({**row, **place}, "wikidata", place["place"], "government-member")
                    for row in answer
                    for place in places[row["position"]]
                ]
        return self._write(path, rows)

    def _evidence(self, row):
        return f"https://www.wikidata.org/wiki/{row['person']}#P39"


def _codes(person, deputy):
    codes = (("wikidata", person),)
    # The code that leads to the votes and to the career.
    return (*codes, (CHAMBER, f"PA{deputy}")) if re.fullmatch(r"\d+", deputy) else codes


def _named(row, name):
    """An item and its label, which is empty rather than the number of the item."""
    item, label = row.get(name, ""), row.get(f"{name}Label", "")
    return {name: item, f"{name}_label": "" if label == item else label}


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
