"""The items of the towns and regions in Wikidata, by the codes of their countries."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass

from data_bridge import Rejection

from .wikidata_government import PLACE_PROPERTIES
from .wikidata_query import WikidataQueryProvider

_ITEM = re.compile(r"Q[1-9][0-9]*")
#: Those of today: neither the codes that ended, nor the places that are gone.
_PLACES = """
SELECT ?place ?code WHERE {
  ?place p:%(code)s ?s . ?s ps:%(code)s ?code ; a wikibase:BestRank .
  FILTER NOT EXISTS { ?s pq:P582 ?end } FILTER NOT EXISTS { ?place wdt:P576 ?gone }
}
"""


@dataclass(frozen=True, kw_only=True)
class ItemRecord:
    #: The code of the place, in one of the schemes of ``PLACE_PROPERTIES``.
    scheme: str
    code: str
    item: str


class WikidataItemsProvider(WikidataQueryProvider):
    name = "wikidata_items"
    display_name = "Wikidata, communes et régions"

    def fetch(self, dataset, path, *, schemes=()):
        found = defaultdict(set)
        with self._open() as session:
            for scheme in schemes:
                for property_, form in PLACE_PROPERTIES[scheme]:
                    for row in self._ask(session, _PLACES % {"code": property_}):
                        match = re.fullmatch(form, row["code"])
                        if match and _ITEM.fullmatch(row["place"]):
                            found[scheme, "".join(match.groups())].add(row["place"])
        rows = [[*key, *sorted(items)] for key, items in sorted(found.items())]
        content = json.dumps(rows, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for scheme, code, *items in json.loads(path.read_bytes()):
            if len(items) > 1:
                # Such as a town and its urban area: nothing says which one is right.
                reason = f"Several items have this code: {', '.join(items)}."
                yield Rejection(f"{scheme}/{code}", reason)
            else:
                yield ItemRecord(scheme=scheme, code=code, item=items[0])
