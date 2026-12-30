"""The countries of the main alliances and organizations, with the days they came and left."""

import hashlib
import json
from collections import defaultdict
from datetime import date

from data_bridge import Rejection
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.links.records import ORGANIZATION, LinkRecord, Partner
from worldincontext.providers.wikidata_events import _after, _date
from worldincontext.providers.wikidata_query import WikidataQueryProvider, values_of
from worldincontext.society.population.records import WIKIDATA

MILITARY, MEMBER = "military-alliance", "membership"
#: Add a line for another one, after a look at its members in Wikidata: many organizations only
#: have a few there, such as the League of Nations or the Gulf Cooperation Council.
_ORGANIZATIONS = {
    "Q7184": MILITARY,  # NATO
    "Q41644": MILITARY,  # Warsaw Pact
    "Q318693": MILITARY,  # Collective Security Treaty Organization
    "Q277252": MILITARY,  # Southeast Asia Treaty Organization
    "Q295875": MILITARY,  # ANZUS
    "Q1065": MEMBER,  # United Nations
    "Q458": MEMBER,  # European Union
    "Q1969730": MEMBER,  # Schengen Area
    "Q8908": MEMBER,  # Council of Europe
    "Q81299": MEMBER,  # Organization for Security and Co-operation in Europe
    "Q7159": MEMBER,  # African Union
    "Q193272": MEMBER,  # Economic Community of West African States
    "Q7172": MEMBER,  # Arab League
    "Q47543": MEMBER,  # Organisation of Islamic Cooperation
    "Q7768": MEMBER,  # Association of Southeast Asian Nations
    "Q123759": MEMBER,  # Organization of American States
    "Q4264": MEMBER,  # Mercosur
    "Q205995": MEMBER,  # Caribbean Community
    "Q7779": MEMBER,  # Commonwealth of Independent States
    "Q7785": MEMBER,  # Commonwealth of Nations
    "Q134102": MEMBER,  # Organisation internationale de la Francophonie
    "Q191582": MEMBER,  # Council for Mutual Economic Assistance
    "Q7825": MEMBER,  # World Trade Organization
    "Q41550": MEMBER,  # Organisation for Economic Co-operation and Development
    "Q166546": MEMBER,  # European Free Trade Association
    "Q170481": MEMBER,  # Asia-Pacific Economic Cooperation
    "Q7795": MEMBER,  # Organization of the Petroleum Exporting Countries
    "Q243630": MEMBER,  # BRICS
    "Q1764511": MEMBER,  # G7
    "Q19771": MEMBER,  # G20
}
#: A country, a sovereign state and a historical country.
_COUNTRIES = ("Q6256", "Q3624078", "Q3024240")
#: The realm is the member, and its main country is the one on the map.
_REALMS = {"Q756617": "Q35", "Q29999": "Q55"}
#: ISO codes of countries that are no more. The map knows these by their item.
_WITHDRAWN = {"BYS", "CSK", "DDR", "SCG", "SUN", "YUG"}
#: A country without a date of entry was a member when the list above was checked.
_CHECKED_ON = date(2025, 12, 31)
_CREATED, _DISSOLVED = "P571", "P576"


class WikidataMembershipsProvider(WikidataQueryProvider):
    """Written by volunteers. Some members have no date of entry."""

    name = "wikidata_memberships"
    display_name = "Wikidata, alliances et organisations"

    def fetch(self, dataset, path):
        with self._open() as session:
            labels = self._labels(session, _ORGANIZATIONS)
            lives = self._ask(
                session,
                "SELECT ?item ?property ?time ?precision WHERE {"
                f" VALUES ?item {{ {values_of(_ORGANIZATIONS)} }} VALUES (?p ?v ?property) {{"
                f" (p:{_CREATED} psv:{_CREATED} '{_CREATED}')"
                f" (p:{_DISSOLVED} psv:{_DISSOLVED} '{_DISSOLVED}') }}"
                " ?item ?p ?s . ?s a wikibase:BestRank ;"
                " ?v [ wikibase:timeValue ?time ; wikibase:timePrecision ?precision ] }",
            )
            members = self._ask(
                session,
                "SELECT DISTINCT ?item ?statement ?country ?start ?startPrecision ?end"
                f" ?endPrecision WHERE {{ VALUES ?item {{ {values_of(_ORGANIZATIONS)} }}"
                f" VALUES ?class {{ {values_of(_COUNTRIES)} }}"
                " ?statement ps:P463 ?item ; wikibase:rank ?rank ."
                " ?country p:P463 ?statement ; wdt:P31 ?class ."
                " FILTER(?rank != wikibase:DeprecatedRank)"
                " OPTIONAL { ?statement pqv:P580 [ wikibase:timeValue ?start ;"
                " wikibase:timePrecision ?startPrecision ] }"
                " OPTIONAL { ?statement pqv:P582 [ wikibase:timeValue ?end ;"
                " wikibase:timePrecision ?endPrecision ] } }",
            )
            countries = sorted({row["country"] for row in members})
            labels |= self._labels(session, countries)
            codes = self._ask(
                session,
                f"SELECT ?item ?code WHERE {{ VALUES ?item {{ {values_of(countries)} }}"
                " ?item wdt:P298 ?code }",
            )
        # The service answers in any order.
        rows = {
            "labels": labels,
            "codes": {row["item"]: row["code"] for row in codes},
            "lives": sorted(lives, key=lambda row: sorted(row.items())),
            "members": sorted(members, key=lambda row: sorted(row.items())),
        }
        content = json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        labels, lives = content["labels"], defaultdict(list)
        for row in content["lives"]:
            lives[row["item"], row["property"]].append(row)
        members = defaultdict(set)
        for row in content["members"]:
            country = _REALMS.get(row["country"], row["country"])
            try:
                start, end = _bound(row, "start"), _bound(row, "end")
            except ValueError as error:
                yield Rejection(f"{row['item']}/{country}", f"{labels.get(country)}: {error}")
                continue
            members[row["item"], country].add((start, end))
        for (item, country), periods in sorted(members.items(), key=lambda pair: pair[0]):
            dated = {period for period in periods if period[0]}
            # The same membership is sometimes there twice, once without its dates.
            for start, end in sorted(dated or periods, key=str):
                key = f"{item}/{country}/{start or '?'}"
                try:
                    valid = _period(start, end, lives, item)
                except ValueError as error:
                    yield Rejection(key, f"{labels.get(country)}: {error}")
                    continue
                yield LinkRecord(
                    key=key,
                    kind=_ORGANIZATIONS[item],
                    origin=_country(country, content),
                    destination=Partner(item, labels.get(item, item), ORGANIZATION),
                    valid=valid,
                    evidence=f"https://www.wikidata.org/wiki/{country}#P463",
                )


def _country(item, content):
    """By its ISO code: several territories of the past can share the item of a country."""
    label = content["labels"].get(item, item)
    code = content["codes"].get(item)
    if code and code not in _WITHDRAWN:
        return Partner(code, label)
    return Partner(item, label, WIKIDATA)


def _bound(row, name):
    return _date(row[name], row[f"{name}Precision"], False) if name in row else None


def _period(start, end, lives, item):
    """From the entry to the exit, or at least within the life of the organization."""

    def life(property_, choose):
        dates = [_date(row["time"], row["precision"], False) for row in lives[item, property_]]
        return choose(dates, key=lambda day: day.earliest) if dates else None

    created, dissolved = life(_CREATED, min), life(_DISSOLVED, max)
    end = end or dissolved
    if start is None:
        if created is None:
            raise ValueError("no date, neither of entry nor of the organization.")
        latest = min(_CHECKED_ON, end.earliest) if end else _CHECKED_ON
        start = PartialDate.between(created.earliest, latest)
    return TemporalRange(start, _after(start, end) if end else PartialDate.open())
