"""Who owns, runs, built or sponsors the monuments and the museums, from Wikidata.

Only companies, public bodies and other organizations: a person or a family that owns a castle
often lives in it.
"""

import hashlib
import json
from collections import defaultdict
from itertools import batched

from data_bridge import Rejection

from worldincontext.links.records import (
    BUILT_MONUMENT,
    MONUMENT,
    OWNS_MONUMENT,
    RUNS_MONUMENT,
    SPONSORS_MONUMENT,
    LinkRecord,
    Partner,
)

from .french_monuments import get_known_monuments
from .wikidata_media import (
    _BATCH,
    _ORGANIZATION,
    _PREFERRED,
    WikidataMediaProvider,
    _life,
    _owned,
    _partner,
)
from .wikidata_query import values_of

_KINDS = {
    "P127": OWNS_MONUMENT,
    "P137": RUNS_MONUMENT,
    "P193": BUILT_MONUMENT,
    "P859": SPONSORS_MONUMENT,
}
#: A town or a region is often the owner. They are not organizations in Wikidata.
_AREA = "Q56061"
_FAMILY, _BUSINESS = "Q8436", "Q4830453"


class WikidataMonumentOwnersProvider(WikidataMediaProvider):
    name = "wikidata_monument_owners"
    display_name = "Wikidata, propriétaires des monuments"

    def fetch(self, dataset, path, *, monuments=(), museums=()):
        """``monuments`` are Wikidata items, and ``museums`` numbers of the ministry of culture."""
        with self._open() as session:
            places = {item: [item] for item in monuments}
            museums = set(museums)
            for row in self._ask(session, "SELECT ?item ?code WHERE { ?item wdt:P539 ?code }"):
                if row["code"] in museums:
                    places.setdefault(row["item"], []).append(row["code"])
            rows = [
                row
                for batch in batched(sorted(places), _BATCH)
                for row in self._statements(session, batch)
            ]
            owners = {row["owner"] for row in rows}
            codes = self._described(session, owners, "P298")
            kept = self._organizations(session, owners, roots=(_ORGANIZATION, _AREA)) | set(codes)
            kept -= self._organizations(session, owners, roots=(_FAMILY,))
            kept -= set(self._described(session, owners, "P31", "wd:Q5"))
            rows = [row for row in rows if row["owner"] in kept]
            items = sorted({row[name] for row in rows for name in ("item", "owner")})
            content = {
                "places": {row["item"]: sorted(places[row["item"]]) for row in rows},
                "said": sorted(rows, key=lambda row: sorted(row.items())),
                "persons": [],
                "media": {},
                "codes": codes,
                "lives": self._lives(session, items),
                "labels": {},
            }
            for batch in batched(items, _BATCH):
                content["labels"] |= self._labels(session, batch)
        text = json.dumps(content, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(text)
        return hashlib.sha256(text).hexdigest()

    def companies_among(self, items):
        """Those that are businesses, among organizations."""
        with self._open() as session:
            return self._organizations(session, items, roots=(_BUSINESS,))

    def _statements(self, session, items):
        properties = " ".join(f"(p:{name} ps:{name} '{name}')" for name in _KINDS)
        return self._ask(
            session,
            "SELECT DISTINCT ?item ?property ?owner ?rank ?share ?start ?startPrecision ?end"
            f" ?endPrecision WHERE {{ VALUES ?item {{ {values_of(items)} }}"
            f" VALUES (?p ?ps ?property) {{ {properties} }}"
            " ?item ?p ?statement . ?statement ?ps ?owner ; wikibase:rank ?rank ."
            " FILTER(?rank != wikibase:DeprecatedRank && ISIRI(?owner)"
            " && STRSTARTS(STR(?owner), STR(wd:Q)))"
            " OPTIONAL { ?statement pq:P1107 ?share }"
            " OPTIONAL { ?statement pqv:P580 [ wikibase:timeValue ?start ;"
            " wikibase:timePrecision ?startPrecision ] }"
            " OPTIONAL { ?statement pqv:P582 [ wikibase:timeValue ?end ;"
            " wikibase:timePrecision ?endPrecision ] } }",
        )

    def read(self, path):
        content = json.loads(path.read_bytes())
        #: The ministry says itself who runs these.
        official = {one["item"] for one in get_known_monuments().values() if not one["is_part"]}
        said = defaultdict(list)
        for row in content["said"]:
            if row["property"] != "P137" or row["item"] not in official:
                said[row["property"], row["owner"], row["item"]].append(row)
        preferred = {
            (row["item"], row["property"]) for row in content["said"] if row["rank"] == _PREFERRED
        }
        for (name, owner, item), rows in sorted(said.items()):
            kind, label = _KINDS[name], content["labels"].get(item)
            if not label:
                yield Rejection(f"{kind}/{owner}/{item}", f"{item} has no name.")
                continue
            if owner == item:
                continue
            for code in content["places"][item]:
                place, prefix = Partner(code, label, MONUMENT), f"{kind}/{code}/"
                if kind == BUILT_MONUMENT:
                    yield _built(owner, item, place, prefix, content)
                else:
                    yield from _owned(
                        owner,
                        item,
                        rows,
                        preferred,
                        content,
                        kind=kind,
                        prefix=prefix,
                        destination=place,
                    )


def _built(owner, item, place, prefix, content):
    """A monument has its builder for ever, even one that has closed since."""
    key = f"{prefix}{owner}"
    try:
        return LinkRecord(
            key=key,
            kind=BUILT_MONUMENT,
            origin=_partner(owner, content),
            destination=place,
            valid=_life(item, content),
            evidence=f"https://www.wikidata.org/wiki/{item}#P193",
        )
    except ValueError as error:
        return Rejection(key, f"{place.label}: {error}")
