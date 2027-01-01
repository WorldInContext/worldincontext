"""What the infrastructures are. The providers use these codes, and the pipelines record them."""

from dataclasses import dataclass, field

ROADS, RAILWAYS, PORTS, AIRPORTS, POWER_PLANTS, CABLES, STATIONS = (
    "roads", "railways", "ports", "airports", "power-plants", "submarine-cables", "stations",
)  # fmt: skip
#: What people visit. They are not networks, but they are places with figures all the same.
MUSEUMS, MONUMENTS, PARKS = "museums", "monuments", "national-parks"

_BY_VISITS = {
    "large": "Plus de 200 000 visites par an",
    "medium": "De 20 000 à 200 000 visites par an",
    "small": "Moins de 20 000 visites par an",
    "unknown": "Visites non connues",
}
_SIZES = ((200_000, "large", 1), (20_000, "medium", 2), (1, "small", 3), (0, "unknown", 3))


def size_of(visits):
    """The category and the rank of a museum or a monument, from the visits of its best year."""
    return next((category, rank) for least, category, rank in _SIZES if visits >= least)


@dataclass(frozen=True)
class InfrastructureKind:
    """See ``django_infrastructures.models.Kind``. These words are only a start: an administrator
    can change them."""

    code: str
    name: str
    description: str
    position: int
    #: The name of each category by code, in the order to show them.
    categories: dict[str, str] = field(hash=False)
    is_line: bool = False
    unit: str = ""


KINDS = {
    kind.code: kind
    for kind in (
        InfrastructureKind(
            ROADS,
            "Routes",
            "Les grands axes, dessinés à l'échelle d'un pays. Le tracé est simplifié.",
            10,
            {
                "major": "Grand axe",
                "secondary": "Route secondaire",
                "other": "Autre route",
                "ferry": "Traversée en bac",
            },
            is_line=True,
        ),
        InfrastructureKind(
            RAILWAYS,
            "Voies ferrées",
            "Les lignes de chemin de fer, dessinées à l'échelle d'un pays. Le tracé est simplifié.",
            20,
            {"railway": "Voie ferrée", "ferry": "Traversée en bac"},
            is_line=True,
        ),
        InfrastructureKind(
            STATIONS,
            "Gares",
            "Les gares où montent des voyageurs. Seules celles de France sont là pour l'instant.",
            25,
            {"large": "Grande gare", "medium": "Gare moyenne", "small": "Petite gare"},
        ),
        InfrastructureKind(
            PORTS, "Ports", "Les principaux ports de mer.", 30, {"seaport": "Port de mer"}
        ),
        InfrastructureKind(
            AIRPORTS,
            "Aéroports",
            "Les aéroports grands et moyens, et les petits qui ont des vols réguliers.",
            40,
            {
                "large": "Grand aéroport",
                "medium": "Aéroport moyen",
                "small": "Petit aéroport",
                "heliport": "Héliport",
                "seaplane": "Base d'hydravions",
            },
        ),
        InfrastructureKind(
            POWER_PLANTS,
            "Centrales électriques",
            "Là où l'électricité est produite, par source d'énergie principale. La puissance est "
            "ce que la centrale peut produire au plus, pas ce qu'elle produit.",
            50,
            {
                "nuclear": "Nucléaire",
                "coal": "Charbon",
                "gas": "Gaz",
                "oil": "Pétrole",
                "hydro": "Hydraulique",
                "wind": "Éolien",
                "solar": "Solaire",
                "biomass": "Biomasse",
                "waste": "Déchets",
                "geothermal": "Géothermie",
                "marine": "Vagues et marées",
                "storage": "Stockage",
                "other": "Autre",
            },
            unit="MW",
        ),
        InfrastructureKind(
            CABLES,
            "Câbles sous-marins",
            "Les câbles de télécommunication posés au fond de la mer.",
            60,
            {
                "active": "En service",
                "unknown": "État non précisé",
                "disused": "Hors service",
            },
            is_line=True,
        ),
        InfrastructureKind(
            MUSEUMS,
            "Musées",
            "Les musées, et combien de personnes les visitent. Seuls ceux de France sont là pour "
            "l'instant.",
            70,
            _BY_VISITS,
        ),
        InfrastructureKind(
            MONUMENTS,
            "Monuments et châteaux",
            "Châteaux, abbayes, phares et autres monuments, et combien de personnes les visitent. "
            "Seuls ceux de France dont la fréquentation est connue sont là pour l'instant.",
            72,
            _BY_VISITS,
        ),
        InfrastructureKind(
            PARKS,
            "Parcs nationaux",
            "Les parcs et les lieux de mémoire que gère un État. Seuls ceux des États-Unis sont "
            "là pour l'instant.",
            75,
            {
                "park": "Parc national",
                "monument": "Monument national",
                "history": "Lieu d'histoire ou de mémoire",
                "other": "Autre site : rivage, rivière, zone de loisirs…",
            },
        ),
    )
}
