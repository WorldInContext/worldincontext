"""The other monuments of France that people visit, from Wikidata.

No administration publishes their visitors together: each owner gives its own, and volunteers
copy them to Wikidata.
"""

import hashlib
import json
from decimal import Decimal

from data_bridge import Rejection

from .french_monuments import get_known_monuments, monument, visits_of
from .wikidata_places import degrees
from .wikidata_query import WikidataQueryProvider, values_of

#: Already among the "musées de France", without their number in Wikidata.
_MUSEUMS = frozenset(
    {
        "Q178065",  # Centre Pompidou
        "Q405543",  # Louvre-Lens
        "Q820892",  # Petit Palais
        "Q1289258",  # Château des ducs de Bretagne
        "Q2274963",  # Palais des archevêques de Narbonne
        "Q3329383",  # Musée Vesunna
        "Q22915876",  # Villa Médicis de Saint-Maur
        "Q23726519",  # Maison des Templiers
    }
)
#: In the list of monuments of the ministry, with visitors.
_ITEMS = "SELECT DISTINCT ?item WHERE { ?item p:P1174/pq:P585 [] ; wdt:P380 [] ; wdt:P17 wd:Q142 }"
#: With the number of a "musée de France". Libraries and archives have readers, not visitors.
_OTHERS = """
    SELECT DISTINCT ?item WHERE {
      VALUES ?item { %s }
      { ?item wdt:P539 [] }
      UNION { ?item wdt:P31/wdt:P279* wd:Q7075 }
      UNION { ?item wdt:P31/wdt:P279* wd:Q166118 }
    }
"""
#: Only the figures of a whole year: the precision of their date is 9.
_VISITS = """
    SELECT DISTINCT ?item ?point ?visits ?date ?town WHERE {
      VALUES ?item { %s }
      ?item wdt:P625 ?point ; p:P1174 ?said .
      ?said psv:P1174/wikibase:quantityAmount ?visits ; wikibase:rank ?rank ;
            pqv:P585 [ wikibase:timeValue ?date ; wikibase:timePrecision 9 ] .
      FILTER(?rank != wikibase:DeprecatedRank)
      OPTIONAL { ?item wdt:P131 ?area . ?area rdfs:label ?town FILTER(LANG(?town) = 'fr') }
    }
"""


class _WikidataMonumentsProvider(WikidataQueryProvider):
    abstract = True

    def fetch(self, dataset, path, **query):
        with self._open() as session:
            items = {row["item"] for row in self._ask(session, _ITEMS)}
            items -= {row["item"] for row in self._ask(session, _OTHERS % values_of(sorted(items)))}
            rows = self._ask(session, _VISITS % values_of(sorted(items)))
            labels = self._labels(session, sorted(items))
        found = {}
        # An item can have several points or towns: always keep the same.
        for row in sorted(rows, key=lambda row: sorted(row.items())):
            one = found.setdefault(
                row["item"],
                {
                    "name": labels.get(row["item"], ""),
                    "point": row["point"],
                    "town": row.get("town", ""),
                    "visits": {},
                },
            )
            said = one["visits"].setdefault(row["date"][:4], [])
            if row["visits"] not in said:
                said.append(row["visits"])
        content = json.dumps(found, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _monuments(self, path):
        """Each monument that no official source has, and its visits by year."""
        official = {one["item"] for one in get_known_monuments().values() if not one["is_part"]}
        for item, one in json.loads(path.read_bytes()).items():
            if item in official or item in _MUSEUMS or not one["name"]:
                continue
            visits, doubtful = {}, []
            for year, said in one["visits"].items():
                if len(said) > 1:
                    doubtful.append(year)
                elif number := int(Decimal(said[0])):
                    visits[int(year)] = number
            yield item, one, visits, doubtful


class WikidataMonumentsProvider(_WikidataMonumentsProvider):
    name = "wikidata_monuments"
    display_name = "Wikidata, monuments"

    def read(self, path):
        for item, one, visits, _ in self._monuments(path):
            latitude, longitude = degrees(one["point"])
            if not visits or latitude is None:
                continue
            yield monument(
                item,
                one["name"],
                [float(longitude), float(latitude)],
                visits=max(visits.values()),
                place=one["town"],
                evidence=f"{self.site_url}wiki/{item}",
            )


class WikidataMonumentVisitsProvider(_WikidataMonumentsProvider):
    name = "wikidata_monument_visits"
    display_name = "Wikidata, fréquentation des monuments"

    def read(self, path):
        for item, one, visits, doubtful in self._monuments(path):
            for year in doubtful:
                yield Rejection(f"{item}/{year}", f"{one['name']}: two figures for {year}.")
            for year, number in sorted(visits.items()):
                yield visits_of(item, one["name"], year, number)
