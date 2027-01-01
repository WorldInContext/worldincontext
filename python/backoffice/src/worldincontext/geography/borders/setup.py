"""The vocabulary of borders: viewpoints, kinds of territories, codes and relations."""

from django_geography_core.models import CodeScheme, Perspective, RelationType, TerritoryType

#: The world without overlaps: what the map shows.
REFERENCE = "reference"
#: Sets of territories, which overlap the ones above.
GROUPS = "reference-groups"
#: The divisions of the countries, by level. Each level covers the one above.
LEVELS = {1: "reference-level-1", 2: "reference-level-2", 3: "reference-level-3"}
#: The levels with too many divisions for a single map: it is asked for one parent at a time.
BY_PARENT = {LEVELS[3]}
#: The local authorities of a country that are not one of its divisions, but cover some.
AUTHORITIES = "reference-authorities"

_FRANCE = (
    "IGN, ADMIN EXPRESS et Parcellaire Express (Licence Ouverte 2.0), avec les changements datés "
    "par l'Insee (Code officiel géographique)"
)
_GERMANY = (
    "© BKG (2026) CC BY 4.0 (https://www.bkg.bund.de, "
    "https://creativecommons.org/licenses/by/4.0/), VG-Hist, simplifié, Datenquellen: "
    "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg-hist.pdf"
)

_GEMEINDEN = (
    "© BKG (2026) CC BY 4.0 (https://www.bkg.bund.de, "
    "https://creativecommons.org/licenses/by/4.0/), VG250, simplifié, Datenquellen: "
    "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg_nuts.pdf, avec "
    "les changements datés par Destatis (Datenlizenz Deutschland – Namensnennung – Version 2.0)"
)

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
    LEVELS[1]: (
        "Régions, Länder et États",
        "Premier niveau sous le pays, d'après son administration. France : régions depuis 1982, "
        f"{_FRANCE}. Allemagne : Länder et Bezirke depuis 1945, {_GERMANY}. États-Unis : États "
        "et territoires depuis 1990, U.S. Census Bureau, Cartographic Boundary Files. "
        "Une zone vide n'est pas encore documentée.",
    ),
    LEVELS[2]: (
        "Départements, Kreise et comtés",
        "Deuxième niveau sous le pays, d'après son administration. France : départements depuis "
        f"1943, {_FRANCE}. Allemagne : Kreise depuis 1945, {_GERMANY}. États-Unis : comtés et "
        "équivalents depuis 1990, U.S. Census Bureau, Cartographic Boundary Files. "
        "Une zone vide n'est pas encore documentée.",
    ),
    LEVELS[3]: (
        "Communes, Gemeinden et villes",
        "Les villes et villages d'un territoire, d'après son administration. France : communes "
        f"depuis 1943, {_FRANCE}. Les limites d'autrefois sont reconstruites : quand le contour "
        "d'une commune disparue n'est pas connu, son sol reste dans celle qui l'a absorbée. "
        f"Allemagne : Gemeinden depuis 1998, {_GEMEINDEN}. États-Unis : villes et lieux "
        "statistiques depuis 1990, U.S. Census Bureau, Cartographic Boundary Files. Les dates de "
        "leurs agrandissements ne sont pas publiées : le contour change en 2000, 2010, 2020 et "
        "2025, et le sol hors des villes n'est pas dessiné.",
    ),
    AUTHORITIES: (
        "Collectivités à statut particulier",
        "Collectivités qui ne sont ni une région ni un département, d'après IGN, ADMIN EXPRESS "
        "(Licence Ouverte 2.0) : Métropole de Lyon depuis 2015 et Collectivité européenne "
        "d'Alsace depuis 2021. Les départements qu'elles recouvrent existent toujours.",
    ),
}
#: The Wikidata items of the places inside a country: see ``items.py``. In a scheme, a code only has
#: one holder at a time, and an item can be of several levels: Paris is a town and a department.
TOWN_ITEM, DIVISION_ITEM, REGION_ITEM = "wikidata-place", "wikidata-division", "wikidata-region"
CODE_SCHEMES = {
    "wikidata": "Wikidata",
    TOWN_ITEM: "Wikidata (communes)",
    DIVISION_ITEM: "Wikidata (départements)",
    REGION_ITEM: "Wikidata (régions)",
    "iso-3166-1-alpha-3": "ISO 3166-1 alpha-3",
    "insee-region": "Insee, Code officiel géographique, régions",
    "insee-departement": "Insee, Code officiel géographique, départements",
    "insee-commune": "Insee, Code officiel géographique, communes",
    "insee-collectivite": "Insee, collectivités territoriales",
    "de-ags": "Amtlicher Gemeindeschlüssel (AGS)",
    "us-fips": "FIPS codes of the United States (states, counties, places)",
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
    "region": "Region of France",
    "departement": "Department of France",
    "land": "Land of Germany",
    "bezirk": "Bezirk of East Germany",
    "kreis": "District of Germany",
    "us-state": "State of the United States",
    "us-territory": "Territory of the United States",
    "us-county": "County or equivalent of the United States",
    "commune": "Municipality of France",
    "gemeinde": "Municipality of Germany, or land outside of any",
    "us-place": "City, town, village or census place of the United States",
    "authority": "Local authority that is not a division of its country",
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
            key=key,
            defaults={
                "name": name,
                "description": description,
                "by_parent": key in BY_PARENT,
            },
        )
    for key, (name, description) in RELATION_TYPES.items():
        RelationType.objects.get_or_create(
            key=key, defaults={"name": name, "description": description}
        )
    for model, names in ((CodeScheme, CODE_SCHEMES), (TerritoryType, TERRITORY_TYPES)):
        for key, name in names.items():
            model.objects.get_or_create(key=key, defaults={"name": name})
