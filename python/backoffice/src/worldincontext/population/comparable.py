"""Which official populations count the same people as the World Bank, by their documentation.

The World Bank counts all residents in the middle of the year. For a national source that counts
on 1 January, it takes the mean of two consecutive years, and it uses Eurostat for the European
Union: https://wb-decis.github.io/population-note/

A pair that is not listed is reported as not comparable. Left out on purpose: metropolitan
France, a part of the country only, and the United States before 1980, where the Census Bureau
adds the armed forces abroad.
"""

from django_indicators.comparison import SamePopulation

from worldincontext.providers.census import RESIDENTS
from worldincontext.providers.census_divisions_population import RESIDENTS_OF_PART
from worldincontext.providers.destatis import WHOLE_GERMANY
from worldincontext.providers.insee import WHOLE_FRANCE
from worldincontext.providers.united_nations import UN_TOTAL
from worldincontext.providers.world_bank import MID_YEAR_RESIDENTS

_MEAN = "Moyenne de deux 1er janvier comparée au milieu de l'année"

#: By the words of the reference, then of the other source.
SAME_POPULATION = {
    # "Differences in the field for France" and "Comparability over time":
    # https://ec.europa.eu/eurostat/cache/metadata/en/demo_gind_esms.htm
    (WHOLE_FRANCE, MID_YEAR_RESIDENTS): SamePopulation(
        reason=f"{_MEAN}, depuis 2014. Différence connue : Eurostat, que reprend la Banque "
        "mondiale, compte Saint-Martin, et l'Insee non. Avant 2014, l'Insee ne compte pas "
        "Mayotte, et la Banque mondiale ne dit pas ce qu'elle en fait.",
        since=2014,
        mean_of_januaries=True,
    ),
    (WHOLE_GERMANY, MID_YEAR_RESIDENTS): SamePopulation(
        reason=f"{_MEAN}, depuis 1991. Avant la réunification, la Banque mondiale ne dit pas "
        "quel territoire elle compte.",
        since=1991,
        mean_of_januaries=True,
    ),
    # The Census Bureau counts on 1 July, which is the middle of the year.
    (RESIDENTS, MID_YEAR_RESIDENTS): SamePopulation(
        reason="Résidents au 1er juillet dans les deux sources, depuis 1980."
    ),
    # Puerto Rico, the only part of the United States that the World Bank counts as a country.
    (RESIDENTS_OF_PART, MID_YEAR_RESIDENTS): SamePopulation(
        reason="Résidents au 1er juillet dans les deux sources."
    ),
    # "WDI uses the July 1 estimate" of the United Nations: see the page at the top.
    (MID_YEAR_RESIDENTS, UN_TOTAL): SamePopulation(
        reason="Population totale au milieu de l'année dans les deux sources."
    ),
}
