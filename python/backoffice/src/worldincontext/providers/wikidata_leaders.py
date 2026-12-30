"""When the career of some persons changed in Wikidata.

It only says whom to read: OrganizationAtlas then reads the person.
"""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from itertools import batched

from data_bridge import fingerprint
from organizationatlas.providers.world.wikidata import WikidataProvider as AtlasWikidata

from .wikidata_query import WikidataQueryProvider, values_of

_BATCH = 100
#: Position held, member of a party, member of something else: what OrganizationAtlas reads.
_CAREER = ("P39", "P102", "P463")


@dataclass(frozen=True)
class LeaderRecord:
    #: The item of the person.
    code: str
    #: Changes with the career.
    digest: str


class WikidataLeadersProvider(WikidataQueryProvider):
    #: Its name in OrganizationAtlas.
    source = AtlasWikidata.name
    name = "wikidata_leaders"
    display_name = "Wikidata, carrières des dirigeants"

    def fetch(self, dataset, path, *, people):
        careers = defaultdict(set)
        claims = " ".join(f"(p:{name} ps:{name})" for name in _CAREER)
        with self._open() as session:
            for batch in batched(sorted(people), _BATCH):
                # Each statement, with its value, its rank and all that is said of it.
                for row in self._ask(
                    session,
                    f"SELECT ?person ?s ?p ?o WHERE {{ VALUES ?person {{ {values_of(batch)} }}"
                    f" VALUES (?claim ?value) {{ {claims} }} ?person ?claim ?s . ?s ?p ?o ."
                    " FILTER(?p = ?value || ?p = wikibase:rank || STRSTARTS(STR(?p), STR(pq:))) }",
                ):
                    careers[row["person"]].add((row["s"], row["p"], row["o"]))
        content = json.dumps(
            {person: sorted(careers[person]) for person in sorted(careers)}, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for person, career in json.loads(path.read_bytes()).items():
            yield LeaderRecord(person, fingerprint(career))
