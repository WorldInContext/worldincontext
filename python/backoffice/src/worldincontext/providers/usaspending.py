import csv
import hashlib
import io
import json
import re
import tempfile
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from data_bridge import DataProvider, DownloadError, Fact, Rejection, download
from django_public_works.amounts import Amount
from django_public_works.loading import WorkFact
from django_public_works.text import searchable
from django_temporal_core import TemporalRange
from django_temporal_core.places import PlaceRef

from .census_places import COUNTY, STATE

_FIRST_YEAR = 2018
_TRANSPORTATION = 62  # In the list of agencies of the source.
_PROGRAM = "20.205"
_FIELD = 1 << 24  # Some descriptions are longer than what csv accepts by default.
_NEW_AWARD = "A1"
#: What is kept of each line, by its name in the file. The rest names the managers of recipients.
_COLUMNS = {
    "state": "prime_award_transaction_place_of_performance_state_fips_code",
    "county": "prime_award_transaction_place_of_performance_county_fips_code",
    "text": "prime_award_base_transaction_description",
    "federal": "total_obligated_amount",
    "other": "total_non_federal_funding_amount",
    "owner": "recipient_name",
    "uei": "recipient_uei",
    "reference": "award_id_fain",
    "start": "period_of_performance_start_date",
    "end": "period_of_performance_current_end_date",
}
_LABELLED = re.compile(r"PROJECT TITLE:(.*?)(?:::::\s*)?(?:PROJECT DESCRIPTION:(.*))?$", re.DOTALL)


class UsaSpendingProvider(DataProvider):
    """Road works in the United States that the federal government helps to pay for."""

    name = "usaspending"
    display_name = "USAspending.gov, Federal-Aid Highway Program"
    site_url = "https://www.usaspending.gov/"
    documentation_url = "https://www.usaspending.gov/download_center/award_data_archive"
    publisher = "U.S. Department of the Treasury"
    license = "Domaine public (administration fédérale des États-Unis)"
    license_url = "https://www.usaspending.gov/about"
    dataset_url = "https://api.usaspending.gov/api/v2/bulk_download/list_monthly_files/"
    citation = "USAspending.gov, Highway Planning and Construction (20.205)"

    def fetch(self, dataset, path):
        awards = {}
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "file"
            for url in _archives(dataset.url, date.today()):
                download(url, file)
                with zipfile.ZipFile(file) as archive:
                    _collect(archive, awards)
        # The first year of the others is before the first file: their date is not known.
        found = [award for _, award in sorted(awards.items()) if award.get("since")]
        content = json.dumps(found, ensure_ascii=False).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for award in json.loads(path.read_bytes()):
            key = award["key"]
            title = _title(award["text"])
            if not title:
                yield Rejection(key, "No title.")
                continue
            try:
                amounts = tuple(_amounts(award))
            except InvalidOperation:
                unreadable = f"{award['federal']!r}, {award['other']!r}"
                yield Rejection(key, f"Unreadable amounts: {unreadable}")
                continue
            yield Fact(
                key,
                WorkFact(
                    title=title,
                    valid=_period(award),
                    place=_place(award),
                    reference=award["reference"],
                    owner_name=award["owner"][:300],
                    owner_scheme="uei" if award["uei"] else "",
                    owner_code=award["uei"],
                    program="Highway Planning and Construction",
                    amounts=amounts,
                    published_on=date.fromisoformat(award["seen"]),
                ),
            )


def _archives(url, today):
    """The last file of each fiscal year, which starts in October."""
    for year in range(_FIRST_YEAR, today.year + (today.month >= 10) + 1):
        query = {"agency": _TRANSPORTATION, "fiscal_year": year, "type": "assistance"}
        try:
            response = requests.post(url, json=query, timeout=60)
            response.raise_for_status()
            files = response.json()["monthly_files"]
        except (requests.RequestException, KeyError) as error:
            raise DownloadError(f"{url}: {error}") from error
        # There is none at the start of a year.
        yield from (file["url"] for file in files if file["fiscal_year"] == year)


def _collect(archive, awards):
    """Keep the last state of each award, and the day of the first one."""
    csv.field_size_limit(_FIELD)
    for name in archive.namelist():
        with archive.open(name) as file:
            for row in csv.DictReader(io.TextIOWrapper(file, "utf-8-sig", newline="")):
                # P: the recipient is a person.
                if row["cfda_number"] != _PROGRAM or "P" in row["business_types_code"]:
                    continue
                key, day = row["assistance_award_unique_key"], row["action_date"]
                award = awards.setdefault(key, {"key": key, "seen": ""})
                if row["action_type_code"] == _NEW_AWARD:
                    award["since"] = min(day, award.get("since", day))
                if day >= award["seen"]:
                    award |= {name: row[column].strip() for name, column in _COLUMNS.items()}
                    award["seen"] = day


def _title(text):
    """The title and the description, without the labels that the source writes in them."""
    text = " ".join(text.split())
    labelled = _LABELLED.search(text)
    title, detail = (
        (part.strip(" :") if part else "" for part in labelled.groups())
        if (labelled)
        else (text, "")
    )
    if not title or searchable(title) in searchable(detail):
        return detail or title
    return title if searchable(detail) in searchable(title) else f"{title} – {detail}"


def _amounts(award):
    federal, other = Decimal(award["federal"] or 0), Decimal(award["other"] or 0)
    # What the source calls the total funding. It can be under zero after a correction.
    for kind, value in (("funding", federal + other), ("grant", federal)):
        if value > 0:
            yield Amount(kind=kind, value=value, currency="USD", with_tax=None)


def _period(award):
    """The dates of the works, or else the year of the award: most have no first day."""
    if award["start"] and award["end"]:
        start, end = date.fromisoformat(award["start"]), date.fromisoformat(award["end"])
        if start < end:
            return TemporalRange(start, end)
    return TemporalRange.whole_year(int(award["since"][:4]))


def _place(award):
    if len(award["county"]) == 5:
        return PlaceRef(scheme=COUNTY, code=award["county"], level="county")
    if len(award["state"]) == 2:
        return PlaceRef(scheme=STATE, code=award["state"], level="state")
    return None
