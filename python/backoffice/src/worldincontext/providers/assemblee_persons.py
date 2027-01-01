"""Everyone in the files of the National Assembly: deputies, senators and ministers since 1997.

``assemblee`` reads the same files for who votes and speaks, with nothing private. This one reads
all they say of a person, through OrganizationAtlas.
"""

import os
import re
import shutil
import zipfile
from dataclasses import dataclass

from data_bridge import DataProvider, Rejection, fingerprint
from organizationatlas.helpers import call_person_service
from organizationatlas.providers._archive import cache_folder
from organizationatlas.providers.europe.france.assemblee_nationale import (
    AssembleeNationaleProvider,
)
from providerkit import Fallback

from .assemblee import _PEOPLE, CHAMBER, AssembleeProvider, copy_files
from .tricoteuses import SITE

_SERVICES = (
    "search_person_by_reference",
    "get_person_roles",
    "get_person_data",
    "get_person_identifiers",
)
#: The bodies whose members hold a public office of the State.
_OFFICES = {"ASSEMBLEE", "SENAT", "GOUVERNEMENT", "MINISTERE", "PRESREP"}


@dataclass(frozen=True)
class PersonRecord:
    #: The name of the source and the code of the person in OrganizationAtlas.
    source: str
    code: str
    #: The same person among those who vote and speak: who gives the code, and the code.
    known_as: tuple[str, str]
    in_office: bool
    #: Changes with anything that the source says of the person.
    digest: str


class AssembleePersonsProvider(DataProvider):
    #: Its name in OrganizationAtlas.
    source = AssembleeNationaleProvider.name
    name = "assemblee_nationale_persons"
    display_name = "Assemblée nationale, carrières"
    site_url = AssembleeProvider.site_url
    documentation_url = AssembleeProvider.documentation_url
    publisher = AssembleeProvider.publisher
    license = AssembleeProvider.license
    license_url = AssembleeProvider.license_url
    citation = "Assemblée nationale, données ouvertes, acteurs, mandats et organes"
    dataset_version = "acteurs, mandats et organes"
    dataset_url = f"{AssembleeProvider.dataset_url}/{_PEOPLE}"

    def find_fallback(self, service_name, dataset, path):
        return Fallback(path, origin=SITE, day=copy_files("people", None, path))

    def read(self, path):
        # OrganizationAtlas keeps its own copy of the file for a day: it must read this one.
        kept = cache_folder() / "assemblee_nationale.zip"
        partial = kept.with_suffix(f".{os.getpid()}")
        shutil.copyfile(path, partial)
        partial.replace(kept)
        with zipfile.ZipFile(path) as archive:
            found = (re.search(r"/PA(\d+)\.json$", name) for name in archive.namelist())
            codes = sorted(match[1] for match in found if match)
        source = AssembleeNationaleProvider()
        for code in codes:
            said = [call_person_service(source, service, code) for service in _SERVICES]
            person, roles = said[:2]
            if not person:
                yield Rejection(f"{source.name}/{code}", "OrganizationAtlas cannot read it.")
                continue
            in_office = any(
                role["body_type"] in _OFFICES and not role.get("valid_to") for role in roles
            )
            yield PersonRecord(
                source.name, code, (CHAMBER, f"PA{code}"), in_office, fingerprint(said)
            )
