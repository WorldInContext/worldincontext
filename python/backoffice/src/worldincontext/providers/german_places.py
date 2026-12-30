"""How the returning officer of Germany designates the places that vote."""

from datetime import date

from worldincontext.society.population.records import ISO, WIKIDATA

#: The register of the Länder, Kreise and municipalities.
REGISTER = "de-ags"
_REUNIFICATION = date(1990, 10, 3)

#: By name in the files: code, and how a French reader says where it is.
LAENDER = {
    "Schleswig-Holstein": ("01", "dans le Schleswig-Holstein"),
    "Hamburg": ("02", "à Hambourg"),
    "Niedersachsen": ("03", "en Basse-Saxe"),
    "Bremen": ("04", "à Brême"),
    "Nordrhein-Westfalen": ("05", "en Rhénanie-du-Nord-Westphalie"),
    "Hessen": ("06", "en Hesse"),
    "Rheinland-Pfalz": ("07", "en Rhénanie-Palatinat"),
    "Baden-Württemberg": ("08", "dans le Bade-Wurtemberg"),
    "Bayern": ("09", "en Bavière"),
    "Saarland": ("10", "en Sarre"),
    "Berlin": ("11", "à Berlin"),
    "Brandenburg": ("12", "dans le Brandebourg"),
    "Mecklenburg-Vorpommern": ("13", "dans le Mecklembourg-Poméranie-Occidentale"),
    "Sachsen": ("14", "en Saxe"),
    "Sachsen-Anhalt": ("15", "en Saxe-Anhalt"),
    "Thüringen": ("16", "en Thuringe"),
}


def country_on(day):
    """The place and the scheme of the country that voted: West Germany until 1990."""
    if day < _REUNIFICATION:
        return {"place": "Q713750", "scheme": WIKIDATA}
    return {"place": "DEU", "scheme": ISO}
