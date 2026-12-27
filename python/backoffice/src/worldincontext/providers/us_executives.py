"""The presidents and vice presidents of the United States, from the data of @unitedstates."""

import hashlib
import json
import tempfile
from datetime import date
from pathlib import Path

import yaml
from data_bridge import DataProvider, Rejection, download
from django_temporal_core import PartialDate

from worldincontext.government.records import OfficeRecord

#: The president leads the government too.
_ROLES = {"prez": ("head-of-state", "head-of-government"), "viceprez": ("deputy-head-of-state",)}


class UsExecutivesProvider(DataProvider):
    """Maintained by volunteers, and dedicated to the public domain.

    The file also gives the birth date and the gender of each person: they are dropped here.
    """

    name = "us_executives"
    display_name = "Presidents and vice presidents of the United States"
    site_url = "https://github.com/unitedstates/congress-legislators"
    documentation_url = site_url
    publisher = "@unitedstates"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = (
        "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/executive.yaml"
    )
    citation = "@unitedstates project, congress-legislators, executive.yaml"

    def fetch(self, dataset, path):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "file"
            download(dataset.url, file)
            people = yaml.safe_load(file.read_bytes())
        kept = [
            {
                "given": person["name"].get("nickname") or person["name"]["first"],
                "family": person["name"]["last"],
                "wikidata": person["id"].get("wikidata", ""),
                "terms": [
                    {name: str(term[name]) for name in ("type", "start", "end")}
                    for term in person["terms"]
                ],
            }
            for person in people
        ]
        content = json.dumps(kept, ensure_ascii=False, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def read(self, path):
        for person in json.loads(path.read_bytes()):
            name = f"{person['given']} {person['family']}"
            codes = (("wikidata", person["wikidata"]),) if person["wikidata"] else ()
            for term in person["terms"]:
                key = f"{name}/{term['type']}/{term['start']}"
                if term["type"] not in _ROLES:
                    yield Rejection(key, f"Unknown office: {term['type']}")
                    continue
                start, end = (date.fromisoformat(term[bound]) for bound in ("start", "end"))
                for role in _ROLES[term["type"]]:
                    yield OfficeRecord(
                        key=key,
                        scheme="iso-3166-1-alpha-3",
                        code="USA",
                        label="United States",
                        role=role,
                        person=name,
                        given_name=person["given"],
                        family_name=person["family"],
                        codes=codes,
                        start=PartialDate.day(start),
                        # The end of the current term is only planned.
                        end=PartialDate.day(end) if end <= date.today() else None,
                    )
