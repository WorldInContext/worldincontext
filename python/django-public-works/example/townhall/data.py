"""Made-up works in two cities, with what real sources leave out."""

from decimal import Decimal

from django_temporal_core import TemporalRange
from django_temporal_core.models import Place, Source

from django_public_works.amounts import Amount, as_json
from django_public_works.contractors import Contractor
from django_public_works.contractors import as_json as contractors_as_json
from django_public_works.models import AmountKind, Work


def load_works():
    AmountKind.objects.create(code="planned_cost", name="Coût prévu", is_cost=True)
    AmountKind.objects.create(code="grant", name="Subvention", is_cost=False, position=1)
    source = Source.objects.create(
        code="sample-works",
        name="Sample works",
        publisher="Nobody",
        url="https://example.org/works",
        license="CC0",
        note="Made up.",
    )
    town = Place.objects.create(
        scheme="sample-town", code="1", name="Ville-Exemple", level="municipality",
        latitude=Decimal("47.2"), longitude=Decimal("6.03"),
        citation="Sample points, CC0",
    )  # fmt: skip
    county = Place.objects.create(scheme="sample-town", code="A", name="Comté", level="county")

    def work(year, title, place, cost=None, grant=None, **values):
        amounts = [
            Amount(kind=kind, value=Decimal(value), currency="EUR", with_tax=False)
            for kind, value in (("planned_cost", cost), ("grant", grant))
            if value is not None
        ]
        return Work.objects.create(
            source=source,
            title=title,
            place=place,
            valid=TemporalRange.whole_year(year),
            amounts=as_json(amounts),
            **values,
        )

    return [
        work(
            2020,
            "Création d'un rond-point",
            town,
            "271336.50",
            "52567",
            program="Routes",
            contractors=contractors_as_json(
                [Contractor(name="Travaux Exemple", scheme="siren", code="000000000")]
            ),
        ),
        work(2020, "Réfection de l'école", town, "90000"),
        work(2020, "Giratoire de la zone d'activité", county, grant="1000"),
        work(2020, "Étude sans lieu", None),
        work(2021, "Aménagement du giratoire", town, "5000"),
    ]
