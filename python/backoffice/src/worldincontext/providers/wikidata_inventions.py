"""The best known inventions and discoveries, from Wikidata."""

import hashlib
import json
from datetime import timedelta
from itertools import batched

from data_bridge import Fact, Rejection
from django_events.loading import EventFact
from django_temporal_core import PartialDate, Precision, TemporalRange

from .wikidata_dates import moment
from .wikidata_events import WIKIDATA
from .wikidata_query import LANGUAGES, WikidataQueryProvider, values_of

INVENTION = "invention"
#: Number of Wikipedias that must have a page about it.
_PAGES = 20
_BATCH = 500
_PEOPLE = 5


class WikidataInventionsProvider(WikidataQueryProvider):
    """What has a known inventor or discoverer, by Wikidata item.

    Lands, celestial bodies and archaeological finds are left out: they were there before.
    """

    name = "wikidata_inventions"
    display_name = "Wikidata, inventions"
    site_url = "https://www.wikidata.org/"
    documentation_url = "https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service"
    publisher = "Wikidata"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = "https://query.wikidata.org/sparql"
    citation = "Wikidata, CC0 1.0"

    def fetch(self, dataset, path):
        with self._open() as session:
            items = {}
            for row in self._ask(
                session,
                "SELECT DISTINCT ?item ?person ?time ?precision WHERE {"
                " ?item wdt:P61 ?person ; wikibase:sitelinks ?pages ; p:P575 ?s ."
                f" FILTER(?pages >= {_PAGES}) ?s a wikibase:BestRank ;"
                " psv:P575 [ wikibase:timeValue ?time ; wikibase:timePrecision ?precision ]"
                # A place, a find kept in a museum, a celestial body, an archaeological find or
                # a fossil.
                " MINUS { ?item wdt:P625 ?point } MINUS { ?item wdt:P195 ?collection }"
                " MINUS { ?item wdt:P31/wdt:P279* wd:Q6999 }"
                " MINUS { ?item wdt:P31/wdt:P279* wd:Q10855061 }"
                " MINUS { ?item wdt:P31/wdt:P279* wd:Q40614 } }",
            ):
                item = items.setdefault(row["item"], {"people": set(), "dates": set()})
                item["people"].add(row["person"])
                item["dates"].add((row["time"], row["precision"]))
            places = {}
            for batch in batched(sorted(items), _BATCH):
                for row in self._ask(
                    session,
                    f"SELECT DISTINCT ?item ?place ?country WHERE {{ VALUES ?item"
                    f" {{ {values_of(batch)} }} OPTIONAL {{ ?item wdt:P189 ?place }}"
                    " OPTIONAL { ?item wdt:P495 ?country } }",
                ):
                    if where := row.get("place") or row.get("country"):
                        places.setdefault(row["item"], set()).add(where)
            linked = {one for item in items.values() for one in item["people"]}
            linked |= {place for found in places.values() for place in found}
            labels = {}
            # An unknown person has an address in place of an item.
            named = {one for one in linked | set(items) if one.startswith("Q")}
            for batch in batched(sorted(named), _BATCH):
                labels |= self._labels(session, batch)
        content = json.dumps(
            {
                "items": {
                    item: {
                        "people": sorted(known["people"]),
                        "dates": sorted(known["dates"]),
                        "places": sorted(one for one in places.get(item, ()) if one in labels),
                    }
                    for item, known in items.items()
                },
                "labels": labels,
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=0,
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels = content["labels"]
        for item, known in content["items"].items():
            title = labels.get(item)
            if not title:
                yield Rejection(item, f"No name in {', '.join(LANGUAGES)}.")
                continue
            try:
                valid = _when(known["dates"])
            except ValueError as error:
                yield Rejection(item, f"{title}: {error}")
                continue
            people = [labels[one] for one in known["people"] if one in labels]
            more = f" et {len(people) - _PEOPLE} autres" if len(people) > _PEOPLE else ""
            yield Fact(
                item,
                EventFact(
                    category=INVENTION,
                    code=item,
                    title=(title[:1].upper() + title[1:])[:300],
                    valid=valid,
                    location=", ".join(labels[place] for place in known["places"]),
                    places=tuple((WIKIDATA, place) for place in known["places"]),
                    citation=f"https://www.wikidata.org/wiki/{item}",
                    note=f"Par {', '.join(people[:_PEOPLE])}{more}." if people else "",
                ),
            )


def _when(dates):
    """The oldest of its dates, for as long as this date is imprecise."""
    moments = [moment(*given) for given in dates]
    if None in moments:
        raise ValueError("before the year 1, which is not supported yet.")
    first = min(moments, key=lambda one: (one.earliest, one.latest))
    if first.latest.year - first.earliest.year > 10:
        raise ValueError("the date is too imprecise.")
    one = timedelta(days=1)
    if first.precision == Precision.DAY:
        return TemporalRange(first, PartialDate.day(first.latest + one))
    return TemporalRange(first, PartialDate.between(first.earliest + one, first.latest + one))
