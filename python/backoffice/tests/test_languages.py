"""The languages, from small files with the form of the real ones: no test uses the network."""

import json
import zipfile

from data_bridge import Rejection

from worldincontext.geography.languages.pipelines import Chinese, French
from worldincontext.providers.unicode_languages import SpeakersProvider
from worldincontext.society.population.pipelines import PopulationPipeline


def read(tmp_path, language):
    def people(**languages):
        return {"languagePopulation": {k: {"_populationPercent": v} for k, v in languages.items()}}

    territories = {
        "FR": people(fr="97", frp="0.094"),
        "MO": people(zh="5", zh_Hant="98"),
        "IC": people(es="99", fr="3"),
        "AQ": {},
    }
    codes = {"FR": {"_alpha3": "FRA"}, "MO": {"_alpha3": "MAC"}, "AQ": {"_alpha3": "ATA"}}
    path = tmp_path / "languages.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, key, content in (
            ("territoryInfo.json", "territoryInfo", territories),
            ("codeMappings.json", "codeMappings", codes),
        ):
            archive.writestr(name, json.dumps({"supplemental": {key: content}}))
    return list(SpeakersProvider(language).read(path))


def test_a_language_is_not_mixed_with_another(tmp_path):
    france, canaries = read(tmp_path, "fr")
    # Not Franco-Provençal, whose code starts with the same letters.
    assert (france.country, str(france.value), france.status) == ("FRA", "97", "estimated")
    assert isinstance(canaries, Rejection)


def test_two_writings_are_the_same_people(tmp_path):
    (macao,) = read(tmp_path, "zh")
    assert (macao.country, str(macao.value)) == ("MAC", "98")


def test_each_language_has_its_own_import():
    assert issubclass(French, PopulationPipeline)
    assert French.provider.name != Chinese.provider.name
    assert French.indicator != Chinese.indicator
