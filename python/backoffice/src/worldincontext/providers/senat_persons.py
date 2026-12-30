"""The senators, as the Senate of France identifies them."""

import csv
from dataclasses import dataclass
from datetime import date

from data_bridge import DataProvider, Rejection

from .senat import SenatProvider


@dataclass(frozen=True)
class SenatorRecord:
    code: str
    given_name: str
    family_name: str
    #: Only used to recognise the person. It is not recorded.
    birth_date: date


class SenatPersonsProvider(DataProvider):
    name = "senat_persons"
    display_name = "Sénat, sénateurs"
    site_url = SenatProvider.site_url
    documentation_url = "https://data.senat.fr/les-senateurs/"
    publisher = SenatProvider.publisher
    license = SenatProvider.license
    license_url = SenatProvider.license_url
    citation = "Sénat, données ouvertes, informations générales sur les sénateurs"
    dataset_version = "informations générales"
    dataset_url = f"{SenatProvider.dataset_url}/senateurs/ODSEN_GENERAL.csv"

    def read(self, path):
        # The Senate starts with its query, on lines of comments.
        with path.open(encoding="cp1252", newline="") as file:
            for row in csv.DictReader(line for line in file if not line.startswith("%")):
                code, birth = row["Matricule"], row["Date naissance"][:10]
                if not birth:
                    continue  # The oldest ones: nothing to recognise them by.
                try:
                    day = date.fromisoformat(birth)
                except ValueError:
                    yield Rejection(code, f"The birth date {birth!r} cannot be read.")
                    continue
                yield SenatorRecord(code, row["Prénom usuel"], row["Nom usuel"], day)
