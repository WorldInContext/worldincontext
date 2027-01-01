"""The best known works of the museums of France, in the Joconde base of the ministry of Culture."""

import csv
import io
import re

import requests
from data_bridge import DownloadError
from urllib3.exceptions import HTTPError

from .french_museums import MUSEUMS_FILE, MinistryProvider
from .museum_works import MuseumWorksProvider, Work, years

_FILE = "https://ministere-culture.s3.sbg.io.cloud.ovh.net/POP/joconde.csv"
#: Number of Wikipedias that must have a page about a work: the base does not say which of its
#: million objects are the best known.
_PAGES = 5
_KEPT = (
    "Auteur", "Titre", "Denomination", "Epoque", "Materiaux_techniques", "Millesime_de_creation",
    "Periode_de_creation",
)  # fmt: skip
#: `2e quart 17e siècle`, `1ère moitié 20e siècle`, `19e siècle`, `2e siècle av JC`
_PERIOD = re.compile(
    r"(?:(?P<part>\d)(?:er|e|ère) (?P<size>quart|moitié) )?(?P<century>\d+)(?:er|e) siècle"
    r"(?P<before> av JC)?"
)
_SIZES = {"quart": 25, "moitié": 50}


class JocondeProvider(MuseumWorksProvider):
    name = "joconde"
    display_name = "Ministère de la Culture, base Joconde"
    site_url = "https://pop.culture.gouv.fr/search/list?base=%5B%22Joconde%22%5D"
    documentation_url = (
        "https://www.data.gouv.fr/datasets/collections-des-musees-de-france-base-joconde"
    )
    publisher = MinistryProvider.publisher
    license = MinistryProvider.license
    license_url = MinistryProvider.license_url
    dataset_url = _FILE
    citation = "Ministère de la Culture, Joconde : catalogue collectif des collections des musées"
    number_property = "P347"
    prefix = "joconde"

    def collect(self, session, wikidata):
        wanted = {
            row["number"]
            for row in self._ask(
                wikidata,
                f"SELECT ?number WHERE {{ ?item wdt:{self.number_property} ?number ;"
                f" wikibase:sitelinks ?pages FILTER(?pages >= {_PAGES}) }}",
            )
        }
        museums = {
            row["Identifiant"]: [row["Nom_officiel"].strip(), row["Ville"], row["Coordonnees"]]
            for row in _rows(session, MUSEUMS_FILE)
        }
        # More than a gigabyte, for a few hundred lines: it is read on the way, and not kept.
        return {
            # The base has its own position for a museum, which is at times in another region.
            row["Reference"]: {name: row[name] or "" for name in _KEPT}
            | {"museum": museums[row["Code_Museofile"]]}
            for row in _rows(session, _FILE)
            if row["Reference"] in wanted and row["Code_Museofile"] in museums
        }

    def work(self, number, kept, artists):
        made, valid = _made(kept)
        museum, town, position = kept["museum"]
        title = kept["Titre"].split(" ; ")[0]
        return Work(
            # Some are in capitals.
            title=title.capitalize() if title.isupper() else title,
            url=f"https://pop.culture.gouv.fr/notice/joconde/{number}",
            names=_names(kept["Auteur"]),
            description=", ".join(
                filter(None, (kept["Denomination"], kept["Materiaux_techniques"]))
            ),
            made=made,
            valid=valid,
            location=f"{museum}, {town}",
            point=tuple(part.strip() for part in position.split(",")),
        )


def _rows(session, url):
    try:
        with session.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            # Or the text can not be read up to its end.
            response.raw.auto_close = False
            lines = io.TextIOWrapper(response.raw, encoding="utf-8-sig", newline="")
            yield from csv.DictReader(lines, delimiter="|")
    except (requests.RequestException, HTTPError, OSError, csv.Error) as error:
        raise DownloadError(f"{url}: {error}") from error


def _names(text):
    """`Boucher François (1703-1770)`: the name as it is written, without the dates."""
    names = (re.sub(r"\s*\(.*", "", one).strip() for one in text.split(";"))
    return tuple(name for name in names if name and "anonyme" not in name.lower())


def _made(kept):
    text = kept["Millesime_de_creation"]
    if found := [int(year) for year in re.findall(r"\b\d{3,4}\b", text)]:
        made, valid = years(min(found), max(found), text)
        limit = next((word for word in ("avant", "après") if word in text), "")
        return f"{limit} {made}" if limit and len(found) == 1 else made, valid
    spans = []
    for match in _PERIOD.finditer(kept["Periode_de_creation"]):
        century, size = int(match["century"]), _SIZES.get(match["size"], 100)
        start = (-century if match["before"] else century - 1) * 100
        start += (int(match["part"] or 1) - 1) * size
        # There is no year 0.
        spans.append(
            (start if match["before"] else start + 1, start + size - bool(match["before"]))
        )
    words = kept["Periode_de_creation"].replace(";", ", ") or kept["Epoque"]
    if not spans:
        return words, years(0, 0)[1]
    return words, years(min(one for one, _ in spans), max(one for _, one in spans))[1]
