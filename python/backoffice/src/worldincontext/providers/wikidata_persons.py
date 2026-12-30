"""Whose studies Wikidata knows, among the persons of some registers.

It only says whom to read, and when they changed: OrganizationAtlas then reads the person.
"""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from itertools import batched

from data_bridge import fingerprint
from organizationatlas.providers.world.wikidata import WikidataProvider as AtlasWikidata

from .senat import CHAMBER as SENATE
from .wikidata_query import WikidataQueryProvider

_BATCH = 300


@dataclass(frozen=True)
class StudiedRecord:
    #: The name of the source and the code of the person in OrganizationAtlas.
    source: str
    code: str
    #: Changes with the studies.
    digest: str


class WikidataPersonsProvider(WikidataQueryProvider):
    #: Its name in OrganizationAtlas.
    source = AtlasWikidata.name
    name = "wikidata_persons"
    display_name = "Wikidata, études"
    #: For each register: its property in Wikidata, and the code from what Wikidata writes. The
    #: Senate has the address of a page there, which ends with the code.
    registers = {
        "assemblee_nationale": ("P4123", "?written"),
        SENATE: ("P1808", 'UCASE(REPLACE(?written, "^.*(.{6})$", "$1"))'),
    }

    def fetch(self, dataset, path, *, codes):
        """``codes`` are those of the persons wanted, by register."""
        studies = defaultdict(set)
        with self._open() as session:
            found = set()
            for register, (property_, code) in self.registers.items():
                wanted = codes.get(register, ())
                rows = self._ask(
                    session,
                    f"SELECT DISTINCT ?person ?code WHERE {{ ?person wdt:{property_} ?written ;"
                    f" p:P69 [] . BIND({code} AS ?code) }}",
                )
                found |= {row["person"] for row in rows if row["code"] in wanted}
            for batch in batched(sorted(found), _BATCH):
                people = " ".join(f"wd:{person}" for person in batch)
                # The statement, its rank, the school, and all that is said of it.
                for row in self._ask(
                    session,
                    f"SELECT ?person ?s ?p ?o WHERE {{ VALUES ?person {{ {people} }}"
                    " ?person p:P69 ?s . ?s ?p ?o . FILTER(?p = wikibase:rank || ?p = ps:P69"
                    " || STRSTARTS(STR(?p), STR(pq:))) }",
                ):
                    studies[row["person"]].add((row["s"], row["p"], row["o"]))
        content = json.dumps(
            {person: sorted(studies[person]) for person in sorted(studies)}, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for person, studies in json.loads(path.read_bytes()).items():
            yield StudiedRecord(self.source, person, fingerprint(studies))
