"""The sectors in which everything that is known of a country is put away.

The themes of the indicators are sectors too, and those of ``configured/catalogue`` use the same
words: a test fails otherwise. An administrator can change the theme of an indicator, even to one
that is not here.
"""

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
ENERGY = "Énergie et mines"
TRANSPORT = "Transports et réseaux"
FARMING = "Agriculture et eau"
ENVIRONMENT = "Environnement"
CLIMATE = "Climat"
HAZARDS = "Risques naturels"
RELATIONS = "Relations entre pays"
MEDIA = "Médias"
CULTURE = "Culture et patrimoine"
HISTORY = "Histoire et événements"

#: In the order of the progress. To add one, add it here, and its icon to the application.
SECTORS = (
    TERRITORY, POLITICS, RIGHTS, POPULATION, LANGUAGES, EDUCATION, HEALTH, SECURITY, EMPLOYMENT,
    ECONOMY, PUBLIC_MONEY, COMPANIES, ENERGY, TRANSPORT, FARMING, ENVIRONMENT, CLIMATE, HAZARDS,
    RELATIONS, MEDIA, CULTURE, HISTORY,
)  # fmt: skip
