"""The vocabulary of borders: viewpoints, kinds of territories, codes and relations."""

from django_geography_core.models import CodeScheme, Perspective, RelationType, TerritoryType

#: The world without overlaps: what the map shows.
REFERENCE = "reference"
#: Sets of territories, which overlap the ones above.
GROUPS = "reference-groups"

PERSPECTIVES = {
    REFERENCE: (
        "Frontières de référence",
        "Contrôle de fait, sans prise de position sur les territoires contestés. Pour chaque "
        "territoire, la source la mieux classée : son administration quand elle publie ses "
        "contours, sinon une source mondiale. Deux sources voisines ne se touchent pas toujours "
        "exactement. France depuis 2025 : IGN, ADMIN EXPRESS (Licence Ouverte 2.0). Allemagne "
        "depuis le 7 octobre 1949 : © BKG (2026) CC BY 4.0 (https://www.bkg.bund.de, "
        "https://creativecommons.org/licenses/by/4.0/), VG-Hist, arrondissements réunis, "
        "Datenquellen: "
        "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg-hist.pdf. "
        "États-Unis et leurs territoires depuis 1990 : U.S. Census Bureau, Cartographic "
        "Boundary Files. "
        "Ailleurs, jusqu'à fin 2024 : Cliopatria (Seshat Global History Databank, "
        "CC BY 4.0, adapté), dont les dates sont à l'année près. "
        "Quelques États que Cliopatria oublie ou dessine dans un autre sont rétablis, avec leur "
        "justification dans les sources. "
        "Autres territoires à partir de 2025 : Natural Earth "
        "(domaine public). Une zone vide n'est pas documentée par la source ; elle n'était pas "
        "forcément inhabitée.",
    ),
    GROUPS: (
        "Ensembles politiques",
        "Empires, unions et alliances, qui recouvrent plusieurs territoires. "
        "Source : Cliopatria (Seshat Global History Databank, CC BY 4.0, adapté).",
    ),
}
CODE_SCHEMES = {
    "wikidata": "Wikidata",
    "iso-3166-1-alpha-3": "ISO 3166-1 alpha-3",
}
TERRITORY_TYPES = {
    "sovereign-country": "Sovereign country",
    "country": "Country within a sovereign state",
    "dependency": "Dependency",
    "disputed": "Disputed territory",
    "indeterminate": "Territory without a settled status",
    "polity": "Historical polity",
    "polity-group": "Set of polities",
    "polity-relation": "Alliance, union or vassalage",
}
PART_OF = "part-of"
TAKES_OVER = "takes-over-land-of"
RELATION_TYPES = {
    PART_OF: ("part of", ""),
    TAKES_OVER: (
        "takes over land of",
        "Computed from the outlines when a territory appears or disappears: both hold a "
        "significant part of the same land, one just after the other. It is not a legal "
        "succession.",
    ),
}


def ensure_source_perspective(code, name, citation):
    """What one source says on its own, before the best one is chosen."""
    Perspective.objects.update_or_create(
        key=code, defaults={"name": f"Source seule : {name}"[:200], "description": citation}
    )


def ensure_vocabulary():
    for key, (name, description) in PERSPECTIVES.items():
        # The descriptions carry the credits: keep them up to date.
        Perspective.objects.update_or_create(
            key=key, defaults={"name": name, "description": description}
        )
    for key, (name, description) in RELATION_TYPES.items():
        RelationType.objects.get_or_create(
            key=key, defaults={"name": name, "description": description}
        )
    for model, names in ((CodeScheme, CODE_SCHEMES), (TerritoryType, TERRITORY_TYPES)):
        for key, name in names.items():
            model.objects.get_or_create(key=key, defaults={"name": name})
