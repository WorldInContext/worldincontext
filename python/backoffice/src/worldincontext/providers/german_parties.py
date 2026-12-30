"""Names and colours of the German parties.

The colours are the usual ones of the press, a little darker where they would not be seen on the
map. They are only the first ones: an administrator can change them.
"""

import re

from django_elections.loading import AffiliationRef

#: By code: name and colour.
_PARTIES = {
    "afd": ("Alternative pour l'Allemagne", "#009EE0"),
    "bp": ("Parti de la Bavière", "#7FB2E5"),
    "bsw": ("Alliance Sahra Wagenknecht", "#7A2350"),
    "cdu": ("Union chrétienne-démocrate", "#2B2B2B"),
    "csu": ("Union chrétienne-sociale en Bavière", "#1C5FA8"),
    "cvp": ("Parti populaire chrétien", "#6B6B6B"),
    "die linke": ("La Gauche", "#B5257A"),
    "die partei": ("Le Parti (satirique)", "#9A4A4A"),
    "dkp": ("Parti communiste allemand", "#8E1B1B"),
    "dp": ("Parti allemand", "#5B7FA6"),
    "dps": ("Parti démocratique de Sarre", "#E0B000"),
    "drp": ("Parti allemand du Reich", "#5C4A3D"),
    "dvu": ("Union du peuple allemand", "#6E5A48"),
    "familie": ("Parti des familles", "#C98B5A"),
    "fdp": ("Parti libéral-démocrate", "#E8B900"),
    "freie wähler": ("Électeurs libres", "#F08C2E"),
    "gb/bhe": ("Bloc des expulsés et des spoliés", "#A9763B"),
    "hamburg block": ("Bloc de la CDU, du FDP et d'autres partis", "#4A4A4A"),
    "grüne": ("Les Verts", "#46962B"),
    "heimat": ("La Patrie, NPD jusqu'en 2023", "#7B4A22"),
    "kpd": ("Parti communiste d'Allemagne", "#A31616"),
    "mlpd": ("Parti marxiste-léniniste d'Allemagne", "#8E1B1B"),
    "piraten": ("Parti pirate", "#E08A00"),
    "rep": ("Les Républicains", "#4F5D75"),
    "sed": ("Parti socialiste unifié", "#8E1B1B"),
    "spd": ("Parti social-démocrate", "#E3000F"),
    "sps": ("Parti social-démocrate de Sarre", "#E3000F"),
    "ssw": ("Fédération des électeurs du Schleswig du Sud", "#5B5EA6"),
    "tierschutzpartei": ("Parti pour la protection des animaux", "#3E8E8A"),
    "volt": ("Volt", "#562883"),
    "wav": ("Union pour la reconstruction économique", "#8A8F2A"),
    "zentrum": ("Parti du centre", "#6F8FAF"),
    "ödp": ("Parti écologiste-démocrate", "#E57A00"),
}
#: The other names of the same party, over the years and the Länder.
_SAME = {
    "bhe": "gb/bhe",
    "bü90/gr/ufv": "grüne",
    "die grünen": "grüne",
    "die linke.": "die linke",
    "die tierschutzpartei": "tierschutzpartei",
    "dvp": "fdp",  # In Baden-Württemberg, before the party of the whole country.
    "f.d.p.": "fdp",
    "fdp/dps": "fdp",
    "fdp/dvp": "fdp",
    "fw freie wähler": "freie wähler",
    "grüne/al": "grüne",
    "grüne/gal": "grüne",
    "kp": "kpd",
    "ldp": "fdp",
    "ll-pds": "die linke",
    "ll/pds": "die linke",
    "npd": "heimat",
    "pds": "die linke",
    "pds/ll": "die linke",
    "sed-w": "sed",
    "sew": "sed",
    "volt hamburg": "volt",
}


def code_of(name):
    """The code of a short name, which the files do not always write in the same way."""
    return re.sub(r"\s+", " ", name).strip().casefold()


def party(name):
    """The party that a short name designates, or None if it is not one of the main ones."""
    code = _SAME.get(code_of(name), code_of(name))
    if code not in _PARTIES:
        return None
    known, color = _PARTIES[code]
    return AffiliationRef(scheme="de-party", code=code, name=known, color=color)
