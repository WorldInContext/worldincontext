"""What the public administrations spend, collect and owe, in total and by category.

To add a country or a source, write a provider that yields ``FigureRecord``, with the codes of
``SPENDING`` or ``TAXES`` in ``dimensions`` for a part of the total, then a pipeline here.
"""

from datetime import timedelta
from functools import partial

from django_data_coverage.models import Authority, Role

from worldincontext.figures.pipelines import CityFigures, DivisionFigures
from worldincontext.figures.statistics import Statistic, StatisticPipeline
from worldincontext.providers.dgfip import (
    DgfipCommunesCostsProvider,
    DgfipCommunesDebtProvider,
    DgfipCommunesEquipmentProvider,
    DgfipDivisionsCostsProvider,
    DgfipDivisionsDebtProvider,
    DgfipDivisionsEquipmentProvider,
)
from worldincontext.providers.eurostat import EurostatSpendingProvider, EurostatTaxesProvider
from worldincontext.providers.imf import (
    ImfBalanceProvider,
    ImfDebtHistoryProvider,
    ImfDebtProvider,
    ImfRevenueHistoryProvider,
    ImfRevenueProvider,
    ImfSpendingHistoryProvider,
    ImfSpendingProvider,
)
from worldincontext.themes import PUBLIC_MONEY

_Amount = partial(Statistic, theme=PUBLIC_MONEY, decimals=1)
_OF_GDP = ("percent-of-gdp", "% du PIB", "% du PIB")
SPENDING = _Amount(
    "public-spending",
    "Dépenses publiques",
    "Tout ce que dépensent l'État, les collectivités et la sécurité sociale dans l'année, "
    "comparé à ce que le pays produit. Les retraites et les remboursements de soins y sont. Ce "
    "n'est pas une part du PIB : une grande partie est reversée aux ménages.",
    _OF_GDP,
    "20 30 40 45 50 55",
    20,
    dimension=(
        "public-function",
        "Fonction",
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
    ),
)
TAXES = _Amount(
    "taxes",
    "Impôts et cotisations",
    "Impôts, taxes et cotisations sociales de l'année, comparés à ce que le pays produit. Un pays "
    "où la retraite ou la santé se paient à des assurances privées a un taux plus bas, sans que "
    "ses habitants paient forcément moins.",
    _OF_GDP,
    "15 20 25 30 35 40",
    21,
    dimension=(
        "tax",
        "Impôt",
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
    ),
)
DEBT = _Amount(
    "public-debt",
    "Dette publique",
    "Tout ce que doivent l'État, les collectivités et la sécurité sociale, comparé à ce que le "
    "pays produit en un an. C'est la dette brute : ce que l'État possède n'en est pas retiré. "
    "100 % ne veut pas dire que le pays est en faillite, car une dette se rembourse sur des "
    "dizaines d'années.",
    _OF_GDP,
    "20 40 60 80 100 150",
    22,
)
BALANCE = _Amount(
    "public-balance",
    "Solde public",
    "Recettes publiques moins dépenses publiques de l'année, comparées à ce que le pays produit. "
    "Sous zéro, c'est un déficit : le pays emprunte la différence.",
    _OF_GDP,
    "-8 -5 -3 0 2 5",
    23,
    low_color="#B4532A",
)
REVENUE = _Amount(
    "public-revenue",
    "Recettes publiques",
    "Tout ce que reçoivent l'État, les collectivités et la sécurité sociale dans l'année : "
    "impôts, cotisations, mais aussi ventes, dividendes, pétrole ou aide d'autres pays.",
    _OF_GDP,
    "15 20 25 30 40 50",
    24,
)
_PER_INHABITANT = ("euro-per-inhabitant", "euros par habitant", "€/hab.")
_WHOSE = (
    "Une commune se compare aux communes, un département aux départements, une région aux "
    "régions : ils n'ont pas les mêmes tâches."
)
LOCAL_DEBT = _Amount(
    "local-debt",
    "Dette des collectivités",
    "Ce que la commune, le département ou la région doit encore à la fin de l'année, divisé par "
    f"son nombre d'habitants. La dette de l'intercommunalité n'y est pas. {_WHOSE}",
    _PER_INHABITANT,
    "100 250 500 750 1000 2000",
    25,
    decimals=0,
)
LOCAL_COSTS = _Amount(
    "local-running-costs",
    "Fonctionnement des collectivités",
    "Ce que la commune, le département ou la région dépense dans l'année pour fonctionner : "
    "salaires, achats, aides sociales, subventions, intérêts. Les travaux n'y sont pas. "
    f"{_WHOSE}",
    _PER_INHABITANT,
    "200 400 600 900 1100 1300 1600 2500",
    26,
    dimension=(
        "local-cost",
        "Dépense",
        {
            "staff": "Personnel",
            "purchases": "Achats et services",
            "social-aid": "Aides à la personne (RSA, autonomie, handicap)",
            "care-homes": "Frais de séjour et d'hébergement (enfants, personnes âgées, handicap)",
            "contributions": "Participations obligatoires (lycées, transports)",
            "subsidies": "Subventions versées",
            "interest": "Charges financières (dont intérêts de la dette)",
        },
    ),
    decimals=0,
)
LOCAL_EQUIPMENT = _Amount(
    "local-equipment",
    "Équipement des collectivités",
    "Ce que la commune, le département ou la région dépense elle-même dans l'année en travaux, "
    "terrains et matériel. Un seul chantier peut multiplier le chiffre d'une petite commune : "
    f"regardez plusieurs années. {_WHOSE}",
    _PER_INHABITANT,
    "50 100 200 300 500 1000",
    27,
    decimals=0,
)


class AmountPipeline(StatisticPipeline):
    # Some series start in 1800, for a few countries only: the rest is not missing.
    is_expected_everywhere = False


class EurostatSpending(AmountPipeline):
    code = "eurostat-public-spending"
    name = "Dépenses publiques par fonction en Europe (Eurostat)"
    provider = EurostatSpendingProvider()
    page = provider.site_url
    authority = Authority.INTERNATIONAL
    statistic = SPENDING


class EurostatTaxes(AmountPipeline):
    code = "eurostat-taxes"
    name = "Impôts et cotisations par type en Europe (Eurostat)"
    provider = EurostatTaxesProvider()
    page = provider.site_url
    authority = Authority.INTERNATIONAL
    statistic = TAXES


class ImfPipeline(AmountPipeline):
    """After Eurostat, whose countries all count in the same way."""

    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    refresh_every = timedelta(days=30)  # Two editions a year.
    position = 1

    @property
    def page(self):
        return f"https://www.imf.org/external/datamapper/{self.provider.series}"


class ImfDebt(ImfPipeline):
    code = "imf-public-debt"
    name = "Dette publique de tous les pays (FMI)"
    provider = ImfDebtProvider()
    statistic = DEBT


class ImfBalance(ImfPipeline):
    code = "imf-public-balance"
    name = "Solde public de tous les pays (FMI)"
    provider = ImfBalanceProvider()
    statistic = BALANCE


class ImfRevenue(ImfPipeline):
    code = "imf-public-revenue"
    name = "Recettes publiques de tous les pays (FMI)"
    provider = ImfRevenueProvider()
    statistic = REVENUE


class ImfSpending(ImfPipeline):
    code = "imf-public-spending"
    name = "Dépenses publiques de tous les pays (FMI)"
    provider = ImfSpendingProvider()
    statistic = SPENDING


class ImfHistory(ImfPipeline):
    """For the years that nobody else gives."""

    position = 2


class ImfDebtHistory(ImfHistory):
    code = "imf-public-debt-history"
    name = "Dette publique depuis 1800 (FMI)"
    provider = ImfDebtHistoryProvider()
    statistic = DEBT


class ImfRevenueHistory(ImfHistory):
    code = "imf-public-revenue-history"
    name = "Recettes publiques depuis 1800 (FMI)"
    provider = ImfRevenueHistoryProvider()
    statistic = REVENUE


class ImfSpendingHistory(ImfHistory):
    code = "imf-public-spending-history"
    name = "Dépenses publiques depuis 1800 (FMI)"
    provider = ImfSpendingHistoryProvider()
    statistic = SPENDING


class DivisionsAccounts(AmountPipeline, DivisionFigures):
    needs = ("ign-france-divisions",)
    page = "https://data.economie.gouv.fr/explore/?q=comptes+individuels+departements+regions"


class FranceDivisionsDebt(DivisionsAccounts):
    code = "dgfip-divisions-debt"
    name = "Dette des départements et régions de France (DGFiP)"
    provider = DgfipDivisionsDebtProvider()
    statistic = LOCAL_DEBT


class FranceDivisionsCosts(DivisionsAccounts):
    code = "dgfip-divisions-costs"
    name = "Dépenses de fonctionnement des départements et régions de France (DGFiP)"
    provider = DgfipDivisionsCostsProvider()
    statistic = LOCAL_COSTS


class FranceDivisionsEquipment(DivisionsAccounts):
    code = "dgfip-divisions-equipment"
    name = "Dépenses d'équipement des départements et régions de France (DGFiP)"
    provider = DgfipDivisionsEquipmentProvider()
    statistic = LOCAL_EQUIPMENT


class CommunesAccounts(AmountPipeline, CityFigures):
    needs = ("ign-france-communes",)
    page = "https://data.economie.gouv.fr/explore/?q=comptes+individuels+des+communes"


class FranceCommunesDebt(CommunesAccounts):
    code = "dgfip-communes-debt"
    name = "Dette des communes de France (DGFiP)"
    provider = DgfipCommunesDebtProvider()
    statistic = LOCAL_DEBT


class FranceCommunesCosts(CommunesAccounts):
    code = "dgfip-communes-costs"
    name = "Dépenses de fonctionnement des communes de France (DGFiP)"
    provider = DgfipCommunesCostsProvider()
    statistic = LOCAL_COSTS


class FranceCommunesEquipment(CommunesAccounts):
    code = "dgfip-communes-equipment"
    name = "Dépenses d'équipement des communes de France (DGFiP)"
    provider = DgfipCommunesEquipmentProvider()
    statistic = LOCAL_EQUIPMENT
