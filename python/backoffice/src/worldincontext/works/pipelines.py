"""The sources of public works, and the registers that give their places a name and a point.

To add a country, write a provider that yields ``Fact`` with a ``WorkFact``, then a
``WorkPipeline``. Its places appear on the map once a ``PlacePipeline`` covers their scheme.
"""

from datetime import timedelta

from django_data_bridge import Pipeline
from django_public_works.loading import PlaceLoader, WorkLoader
from django_public_works.models import AmountKind, Source

from worldincontext.providers.dgcl import DgclProvider
from worldincontext.providers.ign_places import IgnPlacesProvider

#: What the amounts of the sources mean: code, name, description, whether it is a cost.
_KINDS = (
    (
        "planned_cost",
        "Coût prévu",
        "Coût du projet déclaré quand l'aide a été accordée. Le coût final peut être différent.",
        True,
    ),
    (
        "grant",
        "Subvention de l'État",
        "Part payée par l'État. Elle est comprise dans le coût du projet.",
        False,
    ),
)


class WorkPipeline(Pipeline):
    """Works of one source. The provider yields them ready to record."""

    refresh_every = timedelta(days=30)
    #: Page that a reader can open to find the works.
    page: str
    #: What a reader must know to understand this source.
    note = ""

    def get_sink(self):
        return WorkLoader(self.code)

    def prepare(self):
        # Never overwritten: an administrator can change these words.
        for position, (code, name, description, is_cost) in enumerate(_KINDS):
            AmountKind.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": description,
                    "is_cost": is_cost,
                    "position": position,
                },
            )
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.page,
                "license": self.provider.license,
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


class PlacePipeline(Pipeline):
    """Names and points of the places of a register."""

    refresh_every = timedelta(days=30)

    def get_sink(self):
        return PlaceLoader()


class FrancePlaces(PlacePipeline):
    code = "ign-places"
    name = "Communes et départements de France (IGN)"
    provider = IgnPlacesProvider()
