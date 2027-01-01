"""The lines of the application, and the sectors in which everything that is known is put away.

A line is what a reader enters first, such as the history. It has one sector or several.

The themes of the indicators are sectors too, and those of ``configured/catalogue`` use the same
words: a test fails otherwise. An administrator can change the theme of an indicator, even to one
that is not here.
"""

from typing import NamedTuple

TERRITORY = "Territoire"
POLITICS = "Vie politique"
RIGHTS = "Libertés et institutions"
POPULATION = "Population"
LANGUAGES = "Langues"
EDUCATION = "Éducation"
HEALTH = "Santé"
SECURITY = "Sécurité"
EMPLOYMENT = "Emploi"
ECONOMY = "Économie et niveau de vie"
PUBLIC_MONEY = "Argent public"
COMPANIES = "Entreprises"
TOURISM = "Tourisme"
ENERGY = "Énergie et mines"
TRANSPORT = "Transports et réseaux"
FARMING = "Agriculture et eau"
ENVIRONMENT = "Environnement"
CLIMATE = "Climat"
HAZARDS = "Risques naturels"
MEDIA = "Médias"
CULTURE = "Culture et patrimoine"
PEOPLE = "Personnalités"
CREATIONS = "Découvertes et œuvres"
HISTORY = "Histoire et événements"


class Line(NamedTuple):
    #: The packages, the API and the application use it too.
    code: str
    name: str
    sectors: tuple[str, ...]


#: In the order of the application. To add a sector, add it here, and its icon to the application.
#: A new line also needs a name, an icon and a colour in the application.
LINES = (
    Line("geography", "Géographie", (TERRITORY, LANGUAGES)),
    Line("history", "Histoire", (HISTORY,)),
    Line("politics", "Politique", (POLITICS, RIGHTS)),
    Line("economy", "Économie", (ECONOMY, EMPLOYMENT, PUBLIC_MONEY, COMPANIES, TOURISM)),
    Line("society", "Société", (POPULATION, HEALTH, EDUCATION, SECURITY)),
    Line("nature", "Nature", (CLIMATE, HAZARDS, ENVIRONMENT, FARMING)),
    Line("networks", "Réseaux", (TRANSPORT, ENERGY)),
    Line("culture", "Culture et médias", (CULTURE, PEOPLE, CREATIONS, MEDIA)),
)

#: In the order of the progress.
SECTORS = tuple(sector for line in LINES for sector in line.sectors)

#: Where the figures go when an administrator gives them a theme that is not here.
OTHER_LINE = "society"


def line_of(sector):
    """The code of the line of a sector."""
    return next((line.code for line in LINES if sector in line.sectors), OTHER_LINE)
