"""The economy of each country.

To add a series of the World Bank, write a provider of a few lines in ``providers/world_bank.py``
and a pipeline here.
"""

from django_data_coverage.models import Authority, Role
from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Scale, Unit

from worldincontext.providers.world_bank import WorldBankGdpProvider
from worldincontext.society.population.pipelines import PopulationPipeline
from worldincontext.themes import ECONOMY


class WorldBankGdp(PopulationPipeline):
    code = "world-bank-gdp"
    name = "Produit intérieur brut de tous les pays (Banque mondiale)"
    provider = WorldBankGdpProvider()
    followed_by = ("missing-data",)
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = provider.site_url
    indicator = "gdp"
    unit = "current-us-dollar"
    revision = 1

    def prepare(self):
        """Create what is missing, and leave the rest as an administrator chose it."""
        unit, _ = Unit.objects.get_or_create(
            code=self.unit, defaults={"name": "dollars américains courants", "symbol": "$ US"}
        )
        indicator, _ = IndicatorDefinition.objects.get_or_create(
            code=self.indicator,
            defaults={
                "name": "Produit intérieur brut (PIB)",
                "definition": "Valeur de ce que le pays produit dans l'année, au prix et au taux "
                "de change de cette année-là. Un pays peut reculer parce que sa monnaie baisse, "
                "sans produire moins.",
            },
        )
        IndicatorDisplay.objects.get_or_create(
            indicator=indicator,
            defaults={
                "unit": unit,
                "is_published": True,
                "position": 5,
                "theme": ECONOMY,
                "decimals": 0,
                "scale": Scale.MANUAL,
                "limits": "1000000000 10000000000 100000000000 500000000000 1000000000000 "
                "5000000000000",
            },
        )
        super().prepare()
