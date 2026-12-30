"""Companies of several countries from Wikidata, with those that no register has any more."""

import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal
from itertools import batched

import requests
from data_bridge import Rejection
from django_temporal_core import PartialDate, TemporalRange, julian_to_gregorian

from worldincontext.economy.companies.records import CompanyRecord, Headquarters, Said
from worldincontext.providers.wikidata import WikidataProvider, ask

#: Countries searched: ISO 3166-1 alpha-2 and Wikidata item. Add a line for another one.
COUNTRIES = {"FR": "Q142", "DE": "Q183", "US": "Q30"}
_PAGE = 500
_BATCH = 50
#: Business, enterprise, company and public company.
_CLASSES = ("Q4830453", "Q6881511", "Q783794", "Q891723")
_LANGUAGES = ("fr", "en", "de")
#: Identifiers, the most reliable first.
_CODES = {"P1616": "siren", "P5531": "cik", "P1278": "lei"}
_CREATED, _CLOSED, _SEAT, _INDUSTRY = "P571", "P576", "P159", "P452"
_WORKFORCE, _OFFICIAL_NAME, _COUNTRY = "P1128", "P1448", "P17"
#: The only properties kept: the others name people.
_KEPT = (*_CODES, _CREATED, _CLOSED, _SEAT, _INDUSTRY, _WORKFORCE, _OFFICIAL_NAME, _COUNTRY)
_FROM, _TO, _ON, _POSITION = "P580", "P582", "P585", "P625"
_JULIAN = "Q1985786"


class WikidataCompaniesProvider(WikidataProvider):
    """The best known companies of each country, among those with an LEI or closed since.

    Wikidata gives what the registers lack: former companies, and those of countries without an
    open register. It is written by volunteers: official sources come before it.
    """

    name = "wikidata_companies"
    display_name = "Wikidata, sociétés"

    #: Items kept for each query, the best known first.
    limit = 1000

    def queries(self):
        """What to search: one query a country."""
        classes = "|".join(f"P31={name}" for name in _CLASSES)
        for country in COUNTRIES.values():
            yield (
                f"haswbstatement:{classes} haswbstatement:P17={country} "
                f"haswbstatement:{_SEAT} haswbstatement:P1278|{_CLOSED}"
            )

    def content_of(self, entity):
        """What is kept of an item found, with the properties of a company."""
        return {"label": _label(entity), "claims": _claims(entity, _KEPT)}

    def fetch(self, dataset, path, *, items=()):
        with requests.Session() as session:
            session.headers["User-Agent"] = (
                self._get_config_or_env("user_agent") or "python-data-bridge"
            )
            items = set(items)
            for query in self.queries():
                items |= _search(session, query, self.limit)
            companies = _entities(session, items, self.content_of)
            linked = {
                claim["value"]
                for company in companies.values()
                for name in (_SEAT, _INDUSTRY)
                for claim in company["claims"].get(name, ())
            }
            links = _entities(session, linked, _link_content)
        content = json.dumps(
            {"companies": companies, "links": links}, ensure_ascii=False, sort_keys=True, indent=0
        ).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        for item, company in content["companies"].items():
            try:
                yield _record(item, company, content["links"])
            except (KeyError, TypeError, ValueError) as error:
                yield Rejection(item, f"Unreadable company: {error}")


def _search(session, query, limit):
    found = set()
    for offset in range(0, limit, _PAGE):
        answer = ask(
            session,
            action="query",
            list="search",
            srsearch=query,
            srsort="incoming_links_desc",
            srlimit=_PAGE,
            sroffset=offset,
            srprop="",
            srinfo="",
        )
        page = answer["query"]["search"]
        found |= {result["title"] for result in page}
        if len(page) < _PAGE:
            break
    return found


def _entities(session, items, content_of):
    found = {}
    for batch in batched(sorted(items), _BATCH):
        answer = ask(
            session,
            action="wbgetentities",
            ids="|".join(batch),
            props="labels|claims",
            languages="|".join(_LANGUAGES),
        )
        for key, entity in answer["entities"].items():
            if "missing" not in entity:
                item = entity.get("redirects", {}).get("from", key)
                found[item] = content_of(entity)
    return found


def _label(entity):
    labels = entity.get("labels") or {}
    return next((labels[name]["value"] for name in _LANGUAGES if name in labels), "")


def _value(snak):
    """The value of a statement or a qualifier, or None if Wikidata says it is not known."""
    value = snak.get("datavalue", {}).get("value")
    if isinstance(value, dict) and "id" in value:
        return value["id"]
    return value


def _claims(entity, names):
    """The accepted statements, with their dates and positions, and without the rest."""
    kept = {}
    for name in names:
        claims = [
            {
                "value": _value(claim["mainsnak"]),
                "rank": claim["rank"],
                **{
                    qualifier: _value(claim["qualifiers"][qualifier][0])
                    for qualifier in (_FROM, _TO, _ON, _POSITION)
                    if qualifier in claim.get("qualifiers", {})
                },
            }
            for claim in entity.get("claims", {}).get(name, ())
            if claim["rank"] != "deprecated" and _value(claim["mainsnak"]) is not None
        ]
        if claims:
            kept[name] = claims
    return kept


def _link_content(entity):
    position = _best(_claims(entity, [_POSITION]).get(_POSITION, ()))
    return {"label": _label(entity), "position": position and position["value"]}


def _best(claims):
    """The preferred statement, or the first one."""
    return min(claims, key=lambda claim: claim["rank"] != "preferred", default=None)


def _day(value):
    """A date of Wikidata, as precise as it says. None before year 1 or if it is too vague."""
    if not value or not value["time"].startswith("+"):
        return None
    year, month, day = (int(part) for part in value["time"][1:11].split("-"))
    match value["precision"]:
        case 11 if value["calendarmodel"].endswith(_JULIAN):
            return PartialDate.day(julian_to_gregorian(year, month, day))
        case 11:
            return PartialDate.day(date(year, month, day))
        case 10:
            return PartialDate.month(year, month)
        case 9:
            return PartialDate.year(year)
        case 8:
            return PartialDate.decade(year - year % 10)
        case 7:
            return PartialDate.century((year + 99) // 100)
    return None


def _period(claim, *, otherwise):
    """When a statement holds. ``otherwise`` is its end if Wikidata gives none."""
    start, end = _day(claim.get(_FROM)), _day(claim.get(_TO))
    if start and end and start.earliest >= end.latest:
        # The last day: Wikidata includes it.
        end = PartialDate.day(end.latest + timedelta(days=1))
    if _TO in claim and end is None:
        end = PartialDate.unknown()
    return TemporalRange(start or PartialDate.unknown(), end or otherwise)


def _certain(valid):
    """The first and last days when it surely holds, or None if there are none."""
    if PartialDate.unknown() in (valid.start, valid.end):
        return None
    first, last = valid.start.latest or date.min, valid.end.earliest or date.max
    return (first, last) if first < last else None


def _distinct(facts):
    """The facts that do not contradict those before them: Wikidata can hold both."""
    kept = {}
    for fact in facts:
        mine = _certain(fact.valid)
        others = [_certain(other.valid) for other in kept.values()]
        if mine and any(o and mine[0] < o[1] and o[0] < mine[1] for o in others):
            continue
        kept.setdefault(str(fact.valid.start), fact)
    return list(kept.values())


def _record(item, company, links):
    claims, label = company["claims"], company["label"]
    if not label:
        raise ValueError("no name in the languages read")
    created = _best(claims.get(_CREATED, ()))
    closed = _best(claims.get(_CLOSED, ()))
    start = (created and _day(created["value"])) or PartialDate.unknown()
    end = PartialDate.open()
    if closed:
        end = _day(closed["value"]) or PartialDate.unknown()
    if start.earliest and end.latest and start.earliest >= end.latest:
        raise ValueError(f"closed ({end}) before it was created ({start})")

    seats, names = [], [Said(property="name", value=label[:500], valid=TemporalRange(
        PartialDate.unknown(), PartialDate.open()))]  # fmt: skip
    names += _distinct(
        Said(
            property="name",
            value=claim["value"]["text"][:500],
            valid=_period(claim, otherwise=PartialDate.unknown()),
        )
        for claim in claims.get(_OFFICIAL_NAME, ())
        if claim.get(_FROM)
    )
    preferred = sorted(claims.get(_SEAT, ()), key=lambda claim: claim["rank"] != "preferred")
    for claim in preferred:
        town = links.get(claim["value"])
        position = claim.get(_POSITION) or (town and town["position"])
        if town:
            seats.append(
                Headquarters(
                    valid=_period(claim, otherwise=PartialDate.open()),
                    country=_country(claims),
                    place=town["label"][:300],
                    place_code=claim["value"],
                    latitude=position and _degrees(position["latitude"]),
                    longitude=position and _degrees(position["longitude"]),
                    is_approximate=_POSITION not in claim,
                )
            )
    industry = _best(claims.get(_INDUSTRY, ()))
    activities = [industry] if industry and industry["value"] in links else []
    return CompanyRecord(
        key=item,
        label=label,
        codes=(
            *(
                (scheme, code["value"])
                for name, scheme in _CODES.items()
                for code in [_best(claims.get(name, ()))]
                if code
            ),
            ("wikidata", item),
        ),
        life=TemporalRange(start, end),
        said=(
            *names,
            *(
                Said(
                    property="activity",
                    value=claim["value"],
                    label=links[claim["value"]]["label"][:500],
                    valid=_period(claim, otherwise=PartialDate.open()),
                )
                for claim in activities
            ),
            *_workforce(claims.get(_WORKFORCE, ())),
        ),
        headquarters=tuple(_distinct(seats)),
    )


def _workforce(claims):
    """The number of employees, for the year of the count only."""
    years = {}
    for claim in claims:
        counted = _day(claim.get(_ON))
        if counted and counted.precision in ("day", "month", "year"):
            years.setdefault(counted.earliest.year, claim["value"]["amount"])
    return [
        Said(
            property="workforce",
            value=str(int(Decimal(amount))),
            number=Decimal(amount),
            valid=TemporalRange.whole_year(year),
        )
        for year, amount in sorted(years.items())
    ]


def _country(claims):
    """The country of the company, among those searched, if there is only one."""
    items = {claim["value"] for claim in claims.get(_COUNTRY, ())}
    found = [code for code, item in COUNTRIES.items() if item in items]
    return found[0] if len(found) == 1 and len(items) == 1 else ""


def _degrees(value):
    return Decimal(f"{value:.4f}")
