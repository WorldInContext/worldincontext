"""The vocabulary of offices. A new kind of office is one more line here."""

from django_mandates.models import IdentifierScheme, Role

#: Name, order on screen, and whether several people hold it together.
ROLES = {
    "head-of-state": ("Chef de l'État", 10, False),
    "deputy-head-of-state": ("Vice-président", 15, False),
    "head-of-government": ("Chef du gouvernement", 20, False),
    "regional-executive": ("Dirigeant de l'exécutif local", 30, False),
    "mayor": ("Maire", 40, False),
    "government-member": ("Membres du gouvernement", 50, True),
}
IDENTIFIER_SCHEMES = {
    "wikidata": "Wikidata",
    "govtrack": "GovTrack.us",
    "assemblee-nationale": "Assemblée nationale",
    "gouvernements-5e-republique": "Gouvernements de la Ve République (data.gouv.fr)",
}


def ensure_vocabulary():
    for key, (name, position, _) in ROLES.items():
        Role.objects.get_or_create(key=key, defaults={"name": name, "position": position})
    for key, name in IDENTIFIER_SCHEMES.items():
        IdentifierScheme.objects.get_or_create(key=key, defaults={"name": name})
