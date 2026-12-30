"""What the public administrations spend and collect, in total and by category.

To add a country or a source, write a provider that yields ``PopulationRecord``, with the codes of
``FUNCTIONS`` or ``TAXES`` in ``dimensions`` for a part of the total, then a pipeline here.
"""

from dataclasses import dataclass

from django_data_coverage.models import Authority
from django_indicators.models import (
    Dimension,
    DimensionValue,
    IndicatorDefinition,
    IndicatorDisplay,
    Scale,
    Unit,
)

from worldincontext.population.pipelines import PopulationPipeline
from worldincontext.providers.eurostat import EurostatSpendingProvider, EurostatTaxesProvider
from worldincontext.themes import PUBLIC_MONEY


@dataclass(frozen=True)
class Breakdown:
    """An indicator in % of the GDP whose total is made of categories."""

    code: str
    name: str
    definition: str
    limits: str
    position: int
    dimension: tuple[str, str]
    categories: dict[str, str]

    def show(self):
        """Create what is missing, and leave the rest as an administrator chose it."""
        unit, _ = Unit.objects.get_or_create(
            code="percent-of-gdp", defaults={"name": "% du PIB", "symbol": "% du PIB"}
        )
        indicator, _ = IndicatorDefinition.objects.get_or_create(
            code=self.code, defaults={"name": self.name, "definition": self.definition}
        )
        dimension, _ = Dimension.objects.get_or_create(
            code=self.dimension[0], defaults={"name": self.dimension[1]}
        )
        indicator.dimensions.add(dimension)
        for code, name in self.categories.items():
            DimensionValue.objects.get_or_create(
                dimension=dimension, code=code, defaults={"name": name}
            )
        IndicatorDisplay.objects.get_or_create(
            indicator=indicator,
            defaults={
                "unit": unit,
                "is_published": True,
                "theme": PUBLIC_MONEY,
                "position": self.position,
                "decimals": 1,
                "scale": Scale.MANUAL,
                "limits": self.limits,
            },
        )


SPENDING = Breakdown(
    "public-spending",
    "Dépenses publiques",
    "Tout ce que dépensent l'État, les collectivités et la sécurité sociale dans l'année, "
    "comparé à ce que le pays produit. Les retraites et les remboursements de soins y sont. Ce "
    "n'est pas une part du PIB : une grande partie est reversée aux ménages.",
    "20 30 40 45 50 55",
    20,
    ("public-function", "Fonction"),
    {
        "social-protection": "Protection sociale (retraites, famille, chômage)",
        "health": "Santé",
        "education": "Enseignement",
        "economic-affairs": "Affaires économiques (transports, énergie, entreprises)",
        "general-services": "Services généraux (dont intérêts de la dette)",
        "defence": "Défense",
        "public-order": "Police, justice et pompiers",
        "recreation-culture": "Loisirs, culture et culte",
        "housing": "Logement et équipements collectifs",
        "environment": "Protection de l'environnement",
    },
)
TAXES = Breakdown(
    "taxes",
    "Impôts et cotisations",
    "Impôts, taxes et cotisations sociales de l'année, comparés à ce que le pays produit. Un pays "
    "où la retraite ou la santé se paient à des assurances privées a un taux plus bas, sans que "
    "ses habitants paient forcément moins.",
    "15 20 25 30 35 40",
    21,
    ("tax", "Impôt"),
    {
        "vat": "TVA",
        "customs": "Droits de douane et taxes sur les importations",
        "other-products": "Autres taxes sur les produits (carburants, tabac, alcool)",
        "production": "Impôts sur la production (foncier, salaires)",
        "household-income": "Impôts sur le revenu des ménages",
        "corporate-income": "Impôts sur les bénéfices des sociétés",
        "other-current": "Autres impôts courants",
        "capital": "Impôts sur le capital (successions, donations)",
        "social-contributions": "Cotisations sociales",
    },
)


class BreakdownPipeline(PopulationPipeline):
    """The figures of a ``Breakdown`` from one source."""

    breakdown: Breakdown
    unit = "percent-of-gdp"
    revision = 1

    @property
    def indicator(self):
        return self.breakdown.code

    def prepare(self):
        self.breakdown.show()
        super().prepare()


class EurostatSpending(BreakdownPipeline):
    code = "eurostat-public-spending"
    name = "Dépenses publiques par fonction en Europe (Eurostat)"
    provider = EurostatSpendingProvider()
    page = provider.site_url
    authority = Authority.INTERNATIONAL
    breakdown = SPENDING
    is_expected_everywhere = False  # Only Europe.


class EurostatTaxes(BreakdownPipeline):
    code = "eurostat-taxes"
    name = "Impôts et cotisations par type en Europe (Eurostat)"
    provider = EurostatTaxesProvider()
    page = provider.site_url
    authority = Authority.INTERNATIONAL
    breakdown = TAXES
    is_expected_everywhere = False  # Only Europe.
