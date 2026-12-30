"""The Global LEI System: the identity of the companies that trade on financial markets."""

import hashlib
import json
from datetime import datetime, timedelta
from itertools import batched

import requests
from data_bridge import DataProvider, DownloadError, Rejection
from django_temporal_core import PartialDate, TemporalRange
from providerkit.kit.retry import RateLimitError, call_with_rate_limit

from worldincontext.economy.companies.records import CompanyRecord, Headquarters, Said

_BATCH = 100
#: Registers whose number is a code of ours: RCS and Sirene for France.
_REGISTERS = {"RA000189": "siren", "RA000192": "siren"}
_PERSON = "SOLE_PROPRIETOR"


class GleifProvider(DataProvider):
    """The companies whose LEI is already known, as their national register describes them.

    The LEI has the same form in every country, so it links sources that share no other code.
    There are millions of them, mostly funds: only those asked for are fetched.
    """

    name = "gleif"
    display_name = "GLEIF, Global LEI Index"
    site_url = "https://search.gleif.org/"
    documentation_url = "https://www.gleif.org/en/lei-data/gleif-api"
    publisher = "Global Legal Entity Identifier Foundation (GLEIF)"
    license = "CC0 1.0"
    license_url = "https://www.gleif.org/en/meta/lei-data-terms-of-use"
    dataset_version = "live"
    dataset_url = "https://api.gleif.org/api/v1/lei-records"
    citation = "GLEIF, Global LEI Index, CC0 1.0"

    def fetch(self, dataset, path, *, leis=()):
        found = {}
        with requests.Session() as session:
            for batch in batched(sorted(leis), _BATCH):
                query = {"filter[lei]": ",".join(batch), "page[size]": _BATCH}
                for record in _ask(session, dataset.url, query)["data"]:
                    entity = record["attributes"]["entity"]
                    if entity.get("category") != _PERSON:
                        found[record["id"]] = _content(entity)
        content = json.dumps(found, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for lei, entity in json.loads(path.read_bytes()).items():
            try:
                yield _record(lei, entity)
            except (KeyError, TypeError, ValueError) as error:
                yield Rejection(lei, f"Unreadable company: {error!r}")


def _ask(session, url, query):
    try:
        response = call_with_rate_limit(
            lambda: session.get(url, params=query, timeout=60),
            attempts=5,
            max_wait=120,
            default_wait=60,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, RateLimitError, ValueError) as error:
        raise DownloadError(f"{url}: {error}") from error


def _content(entity):
    """What is used, without the addresses."""
    seat = entity.get("headquartersAddress") or {}
    return {
        "name": entity["legalName"]["name"],
        "register": (entity.get("registeredAt") or {}).get("id"),
        "number": entity.get("registeredAs"),
        "created": entity.get("creationDate"),
        "status": entity.get("status"),
        "closed": (entity.get("expiration") or {}).get("date"),
        "city": seat.get("city"),
        "country": seat.get("country"),
    }


def _day(text):
    """A day. The source gives midnight in the country, but written in universal time."""
    if not text:
        return PartialDate.unknown()
    return PartialDate.day((datetime.fromisoformat(text) + timedelta(hours=12)).date())


def _record(lei, entity):
    now = TemporalRange(PartialDate.unknown(), PartialDate.open())
    codes = [("lei", lei)]
    if scheme := _REGISTERS.get(entity["register"]):
        number = "".join(filter(str.isdigit, entity["number"] or ""))
        if len(number) == 9:
            codes.insert(0, (scheme, number))
    end = _day(entity["closed"])
    if entity["status"] == "ACTIVE" and not entity["closed"]:
        end = PartialDate.open()
    return CompanyRecord(
        key=lei,
        label=entity["name"],
        codes=tuple(codes),
        life=TemporalRange(_day(entity["created"]), end),
        said=(Said(property="name", value=entity["name"][:500], valid=now),),
        headquarters=(
            Headquarters(valid=now, country=entity["country"] or "", place=entity["city"] or ""),
        ),
    )
