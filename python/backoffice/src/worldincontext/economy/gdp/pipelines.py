"""The economy of each country.

To add a series of the World Bank, write a provider of a few lines in ``providers/world_bank.py``
and a pipeline here.
"""

from django_data_coverage.models import Authority, Role

from worldincontext.figures.statistics import Statistic, StatisticPipeline
from worldincontext.providers.world_bank import WorldBankGdpProvider
from worldincontext.themes import ECONOMY


class WorldBankGdp(StatisticPipeline):
    code = "world-bank-gdp"
    name = "Produit intérieur brut de tous les pays (Banque mondiale)"
    provider = WorldBankGdpProvider()
    followed_by = ("missing-data",)
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = provider.site_url
    statistic = Statistic(
        "gdp",
        "Produit intérieur brut (PIB)",
        "Valeur de ce que le pays produit dans l'année, au prix et au taux de change de cette "
        "année-là. Un pays peut reculer parce que sa monnaie baisse, sans produire moins.",
        ("current-us-dollar", "dollars américains courants", "$ US"),
        "1000000000 10000000000 100000000000 500000000000 1000000000000 5000000000000",
        5,
        ECONOMY,
    )
