"""The flags and coats of arms that Wikidata gives to places, with their dates."""

import hashlib
import json
import re
from dataclasses import dataclass
from itertools import batched
from urllib.parse import unquote

from data_bridge import Rejection
from django_temporal_core import PartialDate

from .wikidata_government import PLACE_PROPERTIES, _date
from .wikidata_query import WikidataQueryProvider, values_of

_ITEM = re.compile(r"Q[1-9][0-9]*")
_FILE = "http://commons.wikimedia.org/wiki/Special:FilePath/"
_KINDS = {"P41": "flag", "P94": "coat-of-arms"}
#: The property of the codes of each scheme, and how to write them as we do.
EMBLEM_PROPERTIES = {"iso-3166-1-alpha-3": [("P298", r"([A-Z]{3})")], **PLACE_PROPERTIES}
#: The codes of towns. Tens of thousands have a coat of arms: only their flags are asked for.
_TOWNS = {"P374", "P439", "P774"}
#: Words in the name of a file that say that a flag was never adopted.
_UNOFFICIAL = re.compile(
    r"non[- ]?offici|unoffici|inoffi[zc]iel|propos|vorschlag|cultur|tradition|\(local\)", re.I
)
#: Left out: what only one part or one use has, such as a merchant flag (P518, applies to part).
_SAYS = """
  ?place p:{property} ?s . ?s ps:{property} ?file ; wikibase:rank ?rank .
  FILTER(?rank != wikibase:DeprecatedRank) FILTER NOT EXISTS {{ ?s pq:P518 ?part }}
  OPTIONAL {{ ?s pqv:P580 [ wikibase:timeValue ?start ; wikibase:timePrecision ?startPrecision ] }}
  OPTIONAL {{ ?s pqv:P582 [ wikibase:timeValue ?end ; wikibase:timePrecision ?endPrecision ] }}
  OPTIONAL {{ ?s pq:P582 ?anyEnd }}
"""


@dataclass(frozen=True, kw_only=True)
class EmblemRecord:
    key: str
    #: The code of the place, and its item.
    scheme: str
    code: str
    item: str
    kind: str
    #: Title of the file in Wikimedia Commons.
    file: str
    is_unofficial: bool
    #: Of those of the item, the one to use today.
    is_preferred: bool
    start: PartialDate | None
    end: PartialDate | None
    #: An end can be known to exist without its date.
    has_ended: bool
    evidence: str


class WikidataEmblemsProvider(WikidataQueryProvider):
    name = "wikidata_emblems"
    display_name = "Wikidata, drapeaux et blasons"

    def fetch(self, dataset, path, *, items=(), schemes=()):
        """``items`` are the places known by their item, ``schemes`` those of the other codes."""
        rows = {}
        with self._open() as session:
            known = sorted(item for item in set(items) if _ITEM.fullmatch(item))
            for property_ in _KINDS:
                says = _SAYS.format(property=property_)
                for batch in batched(known, 200):
                    query = f"SELECT * WHERE {{ VALUES ?place {{ {values_of(batch)} }} {says} }}"
                    for row in self._ask(session, query):
                        self._keep(rows, row, property_, "wikidata", row["place"])
                for scheme in schemes:
                    for code, form in EMBLEM_PROPERTIES[scheme]:
                        if code in _TOWNS and property_ != "P41":
                            continue
                        query = f"SELECT * WHERE {{ ?place wdt:{code} ?code . {says} }}"
                        for row in self._ask(session, query):
                            if match := re.fullmatch(form, row["code"]):
                                text = "".join(match.groups())
                                self._keep(rows, row, property_, scheme, text)
        # Sorted, so that the same answers make the same file.
        content = json.dumps(
            [rows[key] for key in sorted(rows)], ensure_ascii=False, sort_keys=True, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _keep(rows, row, property_, scheme, code):
        if not row["file"].startswith(_FILE):
            return  # Known to exist, without an image.
        statement = row["s"].removeprefix("statement/")
        rows[scheme, code, statement] = {
            "scheme": scheme,
            "code": code,
            "item": row["place"],
            "property": property_,
            "statement": statement,
            "file": unquote(row["file"].removeprefix(_FILE)),
            "is_preferred": row["rank"].endswith("#PreferredRank"),
            "start": row.get("start", ""),
            "start_precision": row.get("startPrecision", ""),
            "end": row.get("end", ""),
            "end_precision": row.get("endPrecision", ""),
            "has_ended": "anyEnd" in row,
        }

    def read(self, path):
        for row in json.loads(path.read_bytes()):
            key = f"{row['scheme']}/{row['code']}/{row['statement']}"
            try:
                start = _date(row["start"], row["start_precision"])
                end = _date(row["end"], row["end_precision"])
            except ValueError as error:
                yield Rejection(key, f"{row['file']}: {error}")
                continue
            yield EmblemRecord(
                key=key,
                scheme=row["scheme"],
                code=row["code"],
                item=row["item"],
                kind=_KINDS[row["property"]],
                file=row["file"],
                is_unofficial=bool(_UNOFFICIAL.search(row["file"])),
                is_preferred=row["is_preferred"],
                start=start,
                end=end,
                has_ended=row["has_ended"],
                evidence=f"https://www.wikidata.org/wiki/{row['item']}#{row['property']}",
            )
