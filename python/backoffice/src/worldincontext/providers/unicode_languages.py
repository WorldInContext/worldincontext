import json
import zipfile
from decimal import Decimal

from data_bridge import DataProvider, Rejection
from django_temporal_core import TemporalRange

from worldincontext.society.population.records import PopulationRecord

from .files import download_all

_EDITION = "49.0.0"
#: When this edition came out: the source does not date its figures.
_YEAR = 2026
_FILES = (
    f"https://raw.githubusercontent.com/unicode-org/cldr-json/{_EDITION}/cldr-json/cldr-core/"
    "supplemental/"
)
_SPEAKERS, _CODES = "territoryInfo.json", "codeMappings.json"


class SpeakersProvider(DataProvider):
    """The share of each country that speaks a language, from the Unicode Consortium.

    A country is left out when the source does not name the language there: it may have a few
    speakers, so nothing is said rather than zero.
    """

    name = "unicode_languages"
    display_name = "Unicode CLDR, languages of the territories"
    site_url = "https://cldr.unicode.org/"
    documentation_url = "https://www.unicode.org/reports/tr35/tr35-info.html"
    publisher = "Unicode Consortium"
    license = "Unicode License V3"
    license_url = "https://www.unicode.org/license.txt"
    dataset_version = _EDITION
    dataset_url = _FILES + _SPEAKERS
    citation = f"Unicode Common Locale Data Repository {_EDITION}, Territory-Language Information"

    def __init__(self, language):
        super().__init__(name=f"unicode_languages_{language}", display_name=self.display_name)
        #: As in ISO 639-1.
        self.language = language

    def fetch(self, dataset, path, **query):
        return download_all({_SPEAKERS: dataset.url, _CODES: _FILES + _CODES}, path, compress=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            speakers = _open(archive, _SPEAKERS)["territoryInfo"]
            codes = _open(archive, _CODES)["codeMappings"]
        for short, territory in speakers.items():
            shares = [
                Decimal(about["_populationPercent"])
                for language, about in territory.get("languagePopulation", {}).items()
                # One line for each writing, such as "zh" and "zh_Hant", for the same people.
                if language.partition("_")[0] == self.language
            ]
            if not shares:
                continue
            code = codes.get(short, {}).get("_alpha3")
            if code is None:
                yield Rejection(short, f"The source gives no code of three letters for {short}.")
                continue
            yield PopulationRecord(
                key=code,
                country=code,
                label=short,
                valid=TemporalRange.whole_year(_YEAR),
                value=max(shares),
                status="estimated",
                population="Personnes qui parlent la langue, première langue ou non, "
                "estimation que la source ne date pas",
            )


def _open(archive, name):
    return json.loads(archive.read(name))["supplemental"]
