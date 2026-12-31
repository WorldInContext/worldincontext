import csv
import hashlib
import io
import json
import re
import tempfile
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from data_bridge import DataProvider, Fact, Rejection, download
from django_public_works.amounts import Amount
from django_public_works.loading import WorkFact
from django_public_works.text import searchable
from django_temporal_core import TemporalRange
from django_temporal_core.places import PlaceRef

from .bkg_places import DISTRICT, MUNICIPALITY, BkgPlacesProvider, districts, municipalities

_FIRST_MONTH = (2022, 12)
_FIELD = 1 << 24  # Some descriptions are longer than what csv accepts by default.
_CENT = Decimal("0.01")


class OeffentlicheVergabeProvider(DataProvider):
    """Public works contracts awarded in Germany since December 2022, one per lot.

    The notices also have the names, addresses and phone numbers of contacts and of bidders, who
    can be private persons: only what describes the works is kept, even in the file.
    """

    name = "oeffentliche_vergabe"
    display_name = "Datenservice Öffentlicher Einkauf, Bekanntmachungsservice"
    site_url = "https://oeffentlichevergabe.de/ui/de/"
    documentation_url = (
        "https://oeffentlichevergabe.de/documentation/swagger-ui/opendata/index.html"
    )
    publisher = "Beschaffungsamt des BMI, Datenservice Öffentlicher Einkauf"
    # Written in each notice of the OCDS format.
    license = "CC0 1.0"
    license_url = "https://opendefinition.org/licenses/cc-zero/"
    dataset_url = "https://oeffentlichevergabe.de/api/notice-exports"
    citation = "Datenservice Öffentlicher Einkauf, Bekanntmachungsservice, Auftragsbekanntmachungen"

    def fetch(self, dataset, path):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "file"
            download(BkgPlacesProvider.dataset_url, file)
            codes = {start: code for start, (code, _) in districts(file).items()}
            towns = sorted((codes[code[:5]], code, name) for code, name, *_ in municipalities(file))
            lots = []
            for month in _months(date.today()):
                download(f"{dataset.url}?pubMonth={month}&format=csv.zip", file)
                with zipfile.ZipFile(file) as archive:
                    lots += _awarded_works(archive)
        lots.sort(key=lambda lot: (lot["published"], lot["notice"], lot["lot"]))
        content = json.dumps({"towns": towns, "lots": lots}, ensure_ascii=False).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        towns = _Towns(content["towns"])
        # They are sorted: a notice replaces the former ones about the same lot.
        lots = {f"{lot['procedure']}/{lot['lot']}": lot for lot in content["lots"]}
        for key, lot in lots.items():
            title = _title(*lot["titles"])
            if not title:
                yield Rejection(key, "No title.")
                continue
            try:
                amounts = _amounts(lot["tenders"])
            except InvalidOperation:
                yield Rejection(key, f"Unreadable amount: {lot['tenders'][0][0]!r}")
                continue
            yield Fact(
                key,
                WorkFact(
                    title=title,
                    valid=_period(lot),
                    place=towns.find(lot["places"]),
                    reference=lot["notice"],
                    owner_name=lot["owner"][:300],
                    category_scheme="cpv" if lot["cpv"] else "",
                    category_code=lot["cpv"],
                    amounts=amounts,
                    published_on=date.fromisoformat(lot["published"][:10]),
                ),
            )


def _months(today):
    year, month = _FIRST_MONTH
    while (year, month) <= (today.year, today.month):
        yield f"{year}-{month:02}"
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)


def _awarded_works(archive):
    """The lots of works that were awarded in a month, without any contact or bidder."""
    notices = {_notice(row): row for row in _rows(archive, "notice") if row["formType"] == "result"}

    def by_lot(name):
        found = defaultdict(list)
        for row in _rows(archive, name):
            if _notice(row) in notices:
                found[_notice(row), row.get("lotIdentifier", "")].append(row)
        return found

    purposes, places, tenders = by_lot("purpose"), by_lot("placeOfPerformance"), by_lot("tender")
    durations, classes, contracts = by_lot("duration"), by_lot("classification"), by_lot("contract")
    owners = defaultdict(list)
    for row in _rows(archive, "organisation"):
        private = row["organisationNaturalPerson"] == "true"
        if row["organisationRole"] == "buyer" and _notice(row) in notices and not private:
            owners[_notice(row)].append(" ".join(row["organisationName"].split()))

    for row in _rows(archive, "procedureLotResult"):
        notice, lot = _notice(row), row["lotIdentifier"]
        # Without a winner, there are no works.
        if notice not in notices or row["winnerChosen"] != "selec-w":
            continue
        purpose = next(iter(purposes[notice, lot]), None)
        if not purpose or purpose["mainNature"] != "works":
            continue
        whole = next(iter(purposes[notice, ""]), purpose)
        duration = next(iter(durations[notice, lot]), {})
        signed = [
            contract["contractConclusionDate"] or contract["winnerDecisionDate"]
            for contract in contracts[notice, ""]
        ]
        yield {
            "procedure": notices[notice]["procedureIdentifier"],
            "lot": lot,
            "notice": f"{notice[0]}-{notice[1]}",
            "published": notices[notice]["publicationDate"],
            "titles": [whole["title"], purpose["title"]],
            "owner": ", ".join(dict.fromkeys(owners[notice])),
            "cpv": next((row["mainClassificationCode"] for row in classes[notice, lot]), ""),
            "places": [
                [row["placePerformanceCity"], row["placePerformanceCountrySubdivision"]]
                for row in places[notice, lot]
            ],
            "tenders": [
                [tender["tenderValue"], tender["tenderValueCurrency"]]
                for tender in tenders[notice, lot]
            ],
            "start": duration.get("durationStartDate", ""),
            "end": duration.get("durationEndDate", ""),
            "signed": max(signed, default=""),
        }


def _rows(archive, name):
    csv.field_size_limit(_FIELD)
    with archive.open(f"{name}.csv") as file:
        yield from csv.DictReader(io.TextIOWrapper(file, "utf-8-sig", newline=""))


def _notice(row):
    return row["noticeIdentifier"], row["noticeVersion"]


def _title(whole, lot):
    """Both when they differ: a lot is often only named after a trade, such as the roof."""
    whole, lot = " ".join(whole.split()), " ".join(lot.split())
    if searchable(lot) in searchable(whole):
        return whole
    return lot if searchable(whole) in searchable(lot) else f"{whole} – {lot}"


def _period(lot):
    """The dates of the works, or else the year of the contract."""
    start, end = _day(lot["start"]), _day(lot["end"])
    if start and end and start <= end:
        return TemporalRange(start, end + timedelta(days=1))
    signed = _day(lot["signed"]) or date.fromisoformat(lot["published"][:10])
    return TemporalRange.whole_year(signed.year)


def _day(text):
    """Null when missing, or when it is a date that only fills a form, such as 2999."""
    day = date.fromisoformat(text[:10]) if text else None
    return day if day and 2000 <= day.year < 2100 else None


def _amounts(tenders):
    # Several offers for one lot do not say what each one is worth in it.
    if len(tenders) != 1 or not tenders[0][0]:
        return ()
    ((value, currency),) = tenders
    value = Decimal(value).quantize(_CENT)
    # Buyers who do not want to publish the price write 0 or 1.
    if value <= 1:
        return ()
    return (Amount(kind="contract", value=value, currency=currency, with_tax=None),)


class _Towns:
    """Finds the municipality from its district and its name. Nothing is guessed: if several
    municipalities could be meant, the works only have the district."""

    def __init__(self, rows):
        self.districts, self.names = defaultdict(set), defaultdict(set)
        for district, code, name in rows:
            self.districts[district].add(code)
            # The source often leaves out what follows the name: Lindau (Bodensee).
            for known in (name, re.split(r"[(,/]", name)[0]):
                self.names[district, searchable(known)].add(code)

    def find(self, places):
        regions = {region for _, region in places}
        if len(regions) != 1 or not (known := self.districts.get(*regions)):
            return None
        # A city that is its own district needs no name.
        found = {
            tuple(known if len(known) == 1 else self.names.get((region, searchable(city)), ()))
            for city, region in places
        }
        if len(found) == 1 and len(codes := found.pop()) == 1:
            return PlaceRef(scheme=MUNICIPALITY, code=codes[0], level="municipality")
        return PlaceRef(scheme=DISTRICT, code=regions.pop(), level="district")
