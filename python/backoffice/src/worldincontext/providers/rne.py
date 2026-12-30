"""The French national register of elected officials (Répertoire national des élus)."""

import csv
import hashlib
import json
import re
import tempfile
from datetime import date
from pathlib import Path

from data_bridge import DataProvider, DownloadError, Rejection, download
from django_temporal_core import PartialDate

from worldincontext.politics.government.records import EXECUTIVE, OfficeRecord

_API = "https://www.data.gouv.fr/api/1/datasets/repertoire-national-des-elus-1/"
_NAME, _GIVEN = "Nom de l'élu", "Prénom de l'élu"
_FUNCTION, _SINCE = "Libellé de la fonction", "Date de début de la fonction"
#: Local authorities that are not an ordinary region or department: who leads them, and the
#: places that they are. The others have no place on the map, or are led by a prefect.
_SPECIAL = {
    "69M": ("Président de l'assemblée", [("insee-collectivite", "69M")]),
    "94": ("Président de l'organe exécutif", [("insee-region", "94")]),
    "972": (
        "Président de l'organe exécutif",
        [("insee-region", "02"), ("insee-departement", "972")],
    ),
    "973": ("Président de l'assemblée", [("insee-region", "03"), ("insee-departement", "973")]),
    "975": ("Président de l'assemblée", [("iso-3166-1-alpha-3", "SPM")]),
    "977": ("Président de l'organe exécutif", [("iso-3166-1-alpha-3", "BLM")]),
    "978": ("Président de l'assemblée", [("iso-3166-1-alpha-3", "MAF")]),
    "987": ("Président de l'organe exécutif", [("iso-3166-1-alpha-3", "PYF")]),
    "988": ("Président de l'organe exécutif", [("iso-3166-1-alpha-3", "NCL")]),
}


class RneProvider(DataProvider):
    """What one or several files of the register say of those who lead a local authority.

    The files also give the birth date, the sex and the profession of each person. They are
    dropped here, before anything is kept.
    """

    abstract = True
    site_url = "https://www.data.gouv.fr/datasets/repertoire-national-des-elus-1"
    documentation_url = site_url
    publisher = "Ministère de l'Intérieur"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    citation = "Ministère de l'Intérieur, Répertoire national des élus"
    dataset_version = "live"
    dataset_url = _API
    #: How the names of the files start, and the function that translates their lines.
    files: dict[str, str]

    def fetch(self, dataset, path):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "file"
            download(dataset.url, file)
            resources = json.loads(file.read_bytes())["resources"]
            found = []
            for prefix, method in self.files.items():
                urls = [item["url"] for item in resources if item["title"].startswith(prefix)]
                if len(urls) != 1:
                    raise DownloadError(f"{dataset.url}: {len(urls)} files called {prefix}….")
                download(urls[0], file)
                with file.open(encoding="utf-8-sig", newline="") as text:
                    lines = csv.DictReader(text, delimiter=";")
                    try:
                        found += [row for line in lines for row in getattr(self, method)(line)]
                    except KeyError as error:
                        raise DownloadError(f"{urls[0]}: no column {error}.") from error
        found.sort(key=lambda row: (row["scheme"], row["code"], row["family"], row["given"]))
        content = json.dumps(found, ensure_ascii=False, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _row(line, scheme, code, label, title):
        return {
            "scheme": scheme,
            "code": code,
            "label": label,
            "title": title,
            "family": line[_NAME].strip(),
            "given": line[_GIVEN].strip(),
            "since": line[_SINCE].strip(),
        }

    def read(self, path):
        for row in json.loads(path.read_bytes()):
            family, given = capitalize(row["family"]), row["given"]
            person = f"{given} {family}".strip()
            key = f"{row['scheme']}/{row['code']}/{person}/{row['since']}"
            try:
                start = PartialDate.day(date.fromisoformat(row["since"]))
            except ValueError:
                yield Rejection(key, f"Unreadable date for {row['label']}: {row['since']!r}")
                continue
            yield OfficeRecord(
                key=key,
                scheme=row["scheme"],
                code=row["code"],
                label=row["label"],
                role=EXECUTIVE,
                person=person,
                given_name=given,
                family_name=family,
                start=start,
                title=row["title"],
            )


class RneMayorsProvider(RneProvider):
    name = "rne_mayors"
    display_name = "Répertoire national des élus, maires"
    files = {"elus-maires": "mayors"}

    def mayors(self, line):
        code, label = line["Code de la commune"], line["Libellé de la commune"]
        yield self._row(line, "insee-commune", code, label, "")
        if code == "75056":  # Since 2019, the city is the department too.
            yield self._row(line, "insee-departement", "75", label, "Maire de Paris")


class RneLocalExecutivesProvider(RneProvider):
    name = "rne_local_executives"
    display_name = "Répertoire national des élus, régions et départements"
    files = {
        "elus-conseillers-departementaux": "departments",
        "elus-conseillers-regionaux": "regions",
        "elus-membres-assemblee": "special",
    }

    def departments(self, line):
        if line[_FUNCTION] == "Président du conseil départemental":
            code, label = line["Code du département"], line["Libellé du département"]
            # In Alsace, one authority replaced the two councils.
            scheme = "insee-collectivite" if code == "6AE" else "insee-departement"
            yield self._row(line, scheme, code, label, line[_FUNCTION])

    def regions(self, line):
        if line[_FUNCTION] == "Président du conseil régional":
            code, label = line["Code de la région"], line["Libellé de la région"]
            yield self._row(line, "insee-region", code, label, line[_FUNCTION])

    def special(self, line):
        function, places = _SPECIAL.get(
            line["Code de la collectivité à statut particulier"], ("", ())
        )
        if places and line[_FUNCTION] == function:
            label = line["Libellé de la collectivité à statut particulier"]
            for scheme, code in places:
                yield self._row(line, scheme, code, label, function)


def capitalize(name):
    """``MARTIN-PRÉVEL`` as ``Martin-Prével``. Particles get a capital too."""
    return re.sub(r"\w+", lambda word: word[0].capitalize(), name.lower())
