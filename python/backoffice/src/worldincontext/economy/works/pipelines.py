"""The sources of public works, purchases and grants, and the registers that place them on the map.

To add a country, write a provider that yields ``Fact`` with a ``WorkFact``, then a
``WorkPipeline``. Its places appear on the map once a ``PlacePipeline`` covers their scheme.
"""

from datetime import timedelta

from django_data_bridge import Pipeline
from django_public_works.loading import PlaceLoader, WorkLoader
from django_public_works.models import AmountKind, Nature, Source

from worldincontext.providers.bkg_places import BkgPlacesProvider
from worldincontext.providers.census_places import CensusPlacesProvider
from worldincontext.providers.decp import DecpProvider, DecpPurchasesProvider
from worldincontext.providers.dgcl import DgclProvider
from worldincontext.providers.french_grants import FrenchGrantsProvider
from worldincontext.providers.ign_places import IgnPlacesProvider
from worldincontext.providers.oeffentliche_vergabe import OeffentlicheVergabeProvider
from worldincontext.providers.usaspending import UsaSpendingProvider

#: What the amounts of the sources mean: code, name, description, whether it is a cost.
_KINDS = (
    (
        "planned_cost",
        "Coût prévu",
        "Coût du projet déclaré quand l'aide a été accordée. Le coût final peut être différent.",
        True,
    ),
    (
        "contract",
        "Montant du marché",
        "Montant de l'offre retenue, publié à l'attribution. Le coût final peut être différent.",
        True,
    ),
    (
        "framework_ceiling",
        "Maximum de l'accord-cadre",
        "Montant maximum ou estimé des commandes possibles, publié à la signature. La dépense "
        "peut être bien plus faible.",
        True,
    ),
    (
        "contract_revised",
        "Montant après modification",
        "Montant publié avec la dernière modification du contrat. Certains acheteurs n'y écrivent "
        "que la modification elle-même.",
        True,
    ),
    (
        "funding",
        "Financement prévu",
        "Part de l'État fédéral et part des autres financeurs, réunies par la source. "
        "Le coût final peut être différent.",
        True,
    ),
    (
        "grant",
        "Subvention de l'État",
        "Part payée par l'État. Elle est comprise dans le coût du projet.",
        False,
    ),
    (
        "paid_grant",
        "Subvention versée",
        "Montant payé par l'État dans l'année.",
        False,
    ),
)


class WorkPipeline(Pipeline):
    """Works of one source. The provider yields them ready to record."""

    refresh_every = timedelta(days=30)
    #: Page that a reader can open to find the works.
    page: str
    #: What its lines are.
    nature = Nature.WORKS
    #: What a reader must know to understand this source.
    note = ""

    def get_sink(self):
        return WorkLoader(self.code)

    def prepare(self):
        # Never overwritten: an administrator can change these words.
        for code, name, description, is_cost in _KINDS:
            AmountKind.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": description,
                    "is_cost": is_cost,
                    "position": 0 if is_cost else 1,
                },
            )
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.page,
                "license": self.provider.license,
                "nature": self.nature,
                "note": self.note,
            },
        )


class FranceGrantedWorks(WorkPipeline):
    code = "dgcl-works"
    name = "Projets locaux aidés par l'État en France (DGCL)"
    provider = DgclProvider()
    page = DgclProvider.site_url
    note = (
        "Seulement les projets des collectivités aidés par la DETR, la DSIL, la DPV ou la DSID. "
        "La commune est celle qui porte le projet. L'année est celle de l'aide, pas celle des "
        "travaux."
    )


class FranceAwardedWorks(WorkPipeline):
    code = "decp-works"
    name = "Marchés publics de travaux signés en France (DECP)"
    provider = DecpProvider()
    page = DecpProvider.site_url
    max_duration = timedelta(hours=2)
    note = (
        "Les marchés de travaux que les acheteurs ont publiés, surtout depuis 2019. Une ligne est "
        "un lot. Le lieu est la commune qui passe le marché quand la source ne donne qu'un code "
        "postal partagé ou un département. Les dates vont de la signature à la fin du contrat. "
        "Une entreprise individuelle n'est pas nommée. Les montants aberrants sont laissés vides."
    )


class FrancePurchases(WorkPipeline):
    code = "decp-purchases"
    name = "Marchés publics de fournitures et de services signés en France (DECP)"
    provider = DecpPurchasesProvider()
    page = DecpPurchasesProvider.site_url
    nature = Nature.PURCHASES
    max_duration = timedelta(hours=2)
    note = (
        "Les marchés d'au moins 40 000 € que les acheteurs ont publiés, surtout depuis 2019, sauf "
        "les travaux. Une ligne est un lot. Le lieu est la commune qui passe le marché quand la "
        "source ne donne qu'un code postal partagé ou un département. Les dates vont de la "
        "signature à la fin du contrat. Une entreprise individuelle n'est pas nommée. Les "
        "montants aberrants sont laissés vides."
    )


class FranceGrants(WorkPipeline):
    code = "french-state-grants"
    name = "Subventions de l'État aux associations en France"
    provider = FrenchGrantsProvider()
    page = FrenchGrantsProvider.site_url
    nature = Nature.GRANTS
    note = (
        "Seulement les subventions de l'État, sans celles des communes, des départements, des "
        "régions ni des caisses d'allocations familiales. Le lieu est le siège de l'association "
        "ou de l'établissement payé, pas celui de l'action : beaucoup sont à Paris. L'année 2022 "
        "n'a pas été publiée."
    )


class GermanyAwardedWorks(WorkPipeline):
    code = "oeffentliche-vergabe-works"
    name = "Marchés publics de travaux attribués en Allemagne"
    provider = OeffentlicheVergabeProvider()
    page = OeffentlicheVergabeProvider.site_url
    note = (
        "Seulement les marchés de travaux dont l'attribution est publiée sur ce portail, depuis "
        "décembre 2022. Une ligne est un lot, souvent un seul corps de métier d'un chantier. Les "
        "dates sont celles prévues au marché ; sans elles, l'année est celle du marché."
    )


class UnitedStatesHighwayWorks(WorkPipeline):
    code = "usaspending-highway-works"
    name = "Travaux routiers aidés par l'État fédéral aux États-Unis"
    provider = UsaSpendingProvider()
    page = UsaSpendingProvider.site_url
    note = (
        "Seulement les routes aidées par le programme fédéral des autoroutes, depuis octobre "
        "2017. La source ne donne que le comté. L'année est celle de l'aide quand les dates des "
        "travaux manquent. Des études et de l'entretien y sont aussi. Peu d'aides nouvelles sont "
        "publiées depuis octobre 2025."
    )


class PlacePipeline(Pipeline):
    """Names and points of the places of a register."""

    refresh_every: timedelta | None = timedelta(days=30)

    def get_sink(self):
        return PlaceLoader()


class FrancePlaces(PlacePipeline):
    code = "ign-places"
    name = "Communes et départements de France (IGN)"
    provider = IgnPlacesProvider()


class GermanyPlaces(PlacePipeline):
    code = "bkg-places"
    name = "Communes et arrondissements d'Allemagne (BKG)"
    provider = BkgPlacesProvider()
    refresh_every = None  # A fixed edition: the next one is another address.


class UnitedStatesPlaces(PlacePipeline):
    code = "census-places"
    name = "Comtés des États-Unis (Census Bureau)"
    provider = CensusPlacesProvider()
    refresh_every = None  # A fixed edition: the next one is another address.
