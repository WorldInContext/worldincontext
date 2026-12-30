"""Who speaks the languages shared by many countries.

To add a language, add a pipeline of a few lines.
"""

from django_data_coverage.models import Authority
from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Scale, Unit

from worldincontext.providers.unicode_languages import SpeakersProvider
from worldincontext.society.population.pipelines import PopulationPipeline
from worldincontext.themes import LANGUAGES


class Speakers(PopulationPipeline):
    provider: SpeakersProvider
    followed_by = ()
    refresh_every = None  # The edition is chosen in the provider.
    revision = 1
    authority = Authority.COMMUNITY
    page = "https://www.unicode.org/cldr/charts/latest/supplemental/territory_language_information.html"
    unit = "percent"
    is_expected_everywhere = False
    #: The language, as in "Personnes qui parlent français".
    language: str
    order: int

    def prepare(self):
        """Create what is missing, and leave the rest as an administrator chose it."""
        unit, _ = Unit.objects.get_or_create(
            code=self.unit, defaults={"name": "pour cent", "symbol": "%"}
        )
        indicator, _ = IndicatorDefinition.objects.get_or_create(
            code=self.indicator,
            defaults={
                "name": f"Personnes qui parlent {self.language}",
                "definition": f"Part des habitants qui parlent {self.language}, comme première "
                "langue ou non. C'est un ordre de grandeur. Un pays gris n'est pas cité par la "
                "source : quelques habitants peuvent y parler la langue.",
            },
        )
        IndicatorDisplay.objects.get_or_create(
            indicator=indicator,
            defaults={
                "unit": unit,
                "is_published": True,
                "position": self.order,
                "theme": LANGUAGES,
                "decimals": 1,
                "scale": Scale.MANUAL,
                "limits": "1 5 15 40 70 90",
            },
        )
        super().prepare()


class English(Speakers):
    code = "unicode-english"
    name = "Personnes qui parlent anglais (Unicode)"
    provider = SpeakersProvider("en")
    indicator, language, order = "speakers-of-english", "anglais", 160


class French(Speakers):
    code = "unicode-french"
    name = "Personnes qui parlent français (Unicode)"
    provider = SpeakersProvider("fr")
    indicator, language, order = "speakers-of-french", "français", 161


class Spanish(Speakers):
    code = "unicode-spanish"
    name = "Personnes qui parlent espagnol (Unicode)"
    provider = SpeakersProvider("es")
    indicator, language, order = "speakers-of-spanish", "espagnol", 162


class Portuguese(Speakers):
    code = "unicode-portuguese"
    name = "Personnes qui parlent portugais (Unicode)"
    provider = SpeakersProvider("pt")
    indicator, language, order = "speakers-of-portuguese", "portugais", 163


class Arabic(Speakers):
    code = "unicode-arabic"
    name = "Personnes qui parlent arabe standard (Unicode)"
    provider = SpeakersProvider("ar")
    indicator, language, order = "speakers-of-arabic", "arabe standard", 164


class Russian(Speakers):
    code = "unicode-russian"
    name = "Personnes qui parlent russe (Unicode)"
    provider = SpeakersProvider("ru")
    indicator, language, order = "speakers-of-russian", "russe", 165


class Chinese(Speakers):
    code = "unicode-chinese"
    name = "Personnes qui parlent chinois (Unicode)"
    provider = SpeakersProvider("zh")
    indicator, language, order = "speakers-of-chinese", "chinois", 166
