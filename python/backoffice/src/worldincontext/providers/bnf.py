"""The known people linked to France, as the national library of France describes them."""

import csv
import hashlib
import io
import json
import logging
import re
import time
from itertools import batched

import requests
from data_bridge import DownloadError, Fact, Rejection
from django_biographies.loading import PersonFact
from django_temporal_core import PartialDate, TemporalRange

from .lives import end_of_life, written
from .wikidata_people import ARTS, LETTERS, MUSIC, OTHER, PAGES, SCIENCES, STAGE
from .wikidata_query import WikidataQueryProvider, values_of

logger = logging.getLogger(__name__)

_SERVICE = "https://data.bnf.fr/sparql"
_RECORD = "http://data.bnf.fr/ark:/12148/cb"
#: The service leaves without an answer those who ask again too soon.
_PAUSE = 30
_ATTEMPTS = 5
_BATCH = 400
#: The number of a record, as Wikidata writes it.
_NUMBER = re.compile(r"\d{8}[0-9a-z]")
#: By the start of a class of Dewey, the longest first.
_DOMAINS = {
    "78": MUSIC, "79": STAGE, "7": ARTS, "8": LETTERS, "5": SCIENCES, "6": SCIENCES,
}  # fmt: skip
_LONGEST_TEXT = 300
_QUESTION = """
PREFIX foaf: <http://xmlns.com/foaf/0.1/>
PREFIX rda: <http://rdvocab.info/ElementsGr2/>
PREFIX bio: <http://vocab.org/bio/0.1/>
SELECT ?record ?family ?given ?birth ?death ?text
  (GROUP_CONCAT(?field; separator=" ") AS ?fields)
WHERE {
  VALUES ?record { %s }
  ?record foaf:focus ?person .
  ?person rda:countryAssociatedWithThePerson <http://id.loc.gov/vocabulary/countries/fr> ;
    rda:biographicalInformation ?text ; foaf:familyName ?family .
  OPTIONAL { ?person foaf:givenName ?given }
  OPTIONAL { ?person bio:birth ?birth }
  OPTIONAL { ?person bio:death ?death }
  OPTIONAL { ?person rda:fieldOfActivityOfThePerson ?field }
}
GROUP BY ?record ?family ?given ?birth ?death ?text
"""


class BnfPeopleProvider(WikidataQueryProvider):
    """People by Wikidata item, which gives the number of their record in the library."""

    name = "bnf_people"
    display_name = "BnF, notices de personnes"
    site_url = "https://data.bnf.fr/"
    documentation_url = "https://data.bnf.fr/fr/semanticweb"
    publisher = "Bibliothèque nationale de France"
    license = "Licence Ouverte"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = _SERVICE
    citation = "Bibliothèque nationale de France, data.bnf.fr, Licence Ouverte"

    def fetch(self, dataset, path):
        with self._open() as session:
            people = [
                row["item"]
                for row in self._ask(
                    session,
                    "SELECT ?item WHERE { ?item wikibase:sitelinks ?pages ."
                    " hint:Prior hint:rangeSafe true ."
                    f" FILTER(?pages >= {PAGES}) ?item wdt:P31 wd:Q5 ; wdt:P268 [] }}",
                )
            ]
            numbers = {}
            for batch in batched(sorted(set(people)), 500):
                for row in self._ask(
                    session,
                    f"SELECT ?item ?number WHERE {{ VALUES ?item {{ {values_of(batch)} }}"
                    " ?item wdt:P268 ?number }",
                ):
                    if _NUMBER.fullmatch(row["number"]):
                        numbers[row["number"]] = row["item"]
            records = {}
            for position, batch in enumerate(batched(sorted(numbers), _BATCH)):
                if position:
                    time.sleep(_PAUSE)
                for row in self._records(session, batch):
                    number = row.pop("record").removeprefix(_RECORD)
                    records.setdefault(number, {"item": numbers[number], **row})
        content = json.dumps(records, ensure_ascii=False, sort_keys=True, indent=0).encode()
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def _records(self, session, numbers):
        """Those of people linked to France that have a text."""
        query = _QUESTION % " ".join(f"<{_RECORD}{number}>" for number in numbers)
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                response = session.post(
                    _SERVICE, data={"query": query}, headers={"Accept": "text/csv"}, timeout=60
                )
                response.raise_for_status()
                rows = csv.DictReader(io.StringIO(response.content.decode()))
                if "record" not in (rows.fieldnames or ()):
                    raise ValueError("not the expected table.")
                return list(rows)
            except (requests.RequestException, ValueError) as error:
                if attempt == _ATTEMPTS:
                    raise DownloadError(f"{_SERVICE}: {error}") from error
                logger.info("%s: %s, asked again later.", _SERVICE, error)
                time.sleep(_PAUSE * attempt)

    def read(self, path):
        told = set()
        for number, record in json.loads(path.read_bytes()).items():
            item = record["item"]
            if item in told:
                yield Rejection(number, f"{item} has several records: only the first is used.")
                continue
            told.add(item)
            born, died = written(record["birth"]), written(record["death"])
            yield Fact(
                item,
                PersonFact(
                    code=item,
                    name=f"{record['given']} {record['family']}".strip(),
                    description=_text(record["text"]),
                    domains=_domains(record["fields"]),
                    valid=TemporalRange(
                        born or PartialDate.unknown(),
                        end_of_life(died) if died else PartialDate.unknown(),
                    ),
                    born=record["birth"][:4] if born else "",
                    died=record["death"][:4] if died else "",
                    url=f"https://data.bnf.fr/ark:/12148/cb{number}",
                ),
            )


def _text(written_text):
    """Without the dashes of a catalogue, and never cut in the middle of a sentence."""
    kept = ""
    for sentence in re.split(r"\.?\s+-\s+", written_text.strip()):
        longer = f"{kept}. {sentence}" if kept else sentence
        if len(longer) > _LONGEST_TEXT:
            break
        kept = longer
    return kept or f"{written_text[: _LONGEST_TEXT - 1].rsplit(' ', 1)[0]}…"


def _domains(fields):
    found = set()
    for code in re.findall(r"dewey\.info/class/(\d+)", fields):
        found.add(next((name for start, name in _DOMAINS.items() if code.startswith(start)), OTHER))
    return tuple(sorted(found or {OTHER}))
