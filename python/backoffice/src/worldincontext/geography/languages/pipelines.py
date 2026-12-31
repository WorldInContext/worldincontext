"""Who speaks the languages shared by many countries.

To add a language, add a pipeline of a few lines.
"""

from django_data_coverage.models import Authority

from worldincontext.figures.statistics import CountryStatistic, Statistic
from worldincontext.providers.unicode_languages import SpeakersProvider
from worldincontext.themes import LANGUAGES


class Speakers(CountryStatistic):
    provider: SpeakersProvider
    refresh_every = None  # The edition is chosen in the provider.
    authority = Authority.COMMUNITY
    page = "https://www.unicode.org/cldr/charts/latest/supplemental/territory_language_information.html"


def _speakers(code, language, position):
    """How many speak a language, as in "Personnes qui parlent français"."""
    return Statistic(
        f"speakers-of-{code}",
        f"Personnes qui parlent {language}",
        f"Part des habitants qui parlent {language}, comme première langue ou non. C'est un ordre "
        "de grandeur. Un pays gris n'est pas cité par la source : quelques habitants peuvent y "
        "parler la langue.",
        ("percent", "pour cent", "%"),
        "1 5 15 40 70 90",
        position,
        LANGUAGES,
        decimals=1,
    )


class English(Speakers):
    code = "unicode-english"
    name = "Personnes qui parlent anglais (Unicode)"
    provider = SpeakersProvider("en")
    statistic = _speakers("english", "anglais", 160)


class French(Speakers):
    code = "unicode-french"
    name = "Personnes qui parlent français (Unicode)"
    provider = SpeakersProvider("fr")
    statistic = _speakers("french", "français", 161)


class Spanish(Speakers):
    code = "unicode-spanish"
    name = "Personnes qui parlent espagnol (Unicode)"
    provider = SpeakersProvider("es")
    statistic = _speakers("spanish", "espagnol", 162)


class Portuguese(Speakers):
    code = "unicode-portuguese"
    name = "Personnes qui parlent portugais (Unicode)"
    provider = SpeakersProvider("pt")
    statistic = _speakers("portuguese", "portugais", 163)


class Arabic(Speakers):
    code = "unicode-arabic"
    name = "Personnes qui parlent arabe standard (Unicode)"
    provider = SpeakersProvider("ar")
    statistic = _speakers("arabic", "arabe standard", 164)


class Russian(Speakers):
    code = "unicode-russian"
    name = "Personnes qui parlent russe (Unicode)"
    provider = SpeakersProvider("ru")
    statistic = _speakers("russian", "russe", 165)


class Chinese(Speakers):
    code = "unicode-chinese"
    name = "Personnes qui parlent chinois (Unicode)"
    provider = SpeakersProvider("zh")
    statistic = _speakers("chinese", "chinois", 166)
