"""The world heritage and the monuments.

To add an inventory, write a provider that yields ``Fact`` with a ``SiteFact``, then a pipeline
like this one. The model, the API and the application do not change.
"""

from datetime import timedelta

from django_data_bridge import Pipeline
from django_heritage.loading import SiteLoader
from django_heritage.models import Kind, Source

from worldincontext.providers.wikidata_heritage import MONUMENT, WORLD, WikidataHeritageProvider

_KINDS = (
    (
        WORLD,
        "Patrimoine mondial",
        "Les sites inscrits par l’Unesco à cette date. La liste commence en 1978.",
    ),
    (
        MONUMENT,
        "Monuments",
        "Les monuments aujourd’hui protégés, à partir de leur construction. Ceux dont la "
        "construction n’est pas datée n’apparaissent qu’à partir de leur protection.",
    ),
)


class WikidataHeritage(Pipeline):
    code = "wikidata-heritage"
    name = "Patrimoine mondial et monuments (Wikidata)"
    provider = WikidataHeritageProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    note = (
        "Une encyclopédie écrite par des bénévoles, avec les oublis que cela suppose. Les "
        "monuments sont ceux dont parlent au moins dix Wikipédias : l’Europe et l’Amérique du "
        "Nord y sont mieux décrites que le reste du monde. Une date de construction peut être "
        "celle du premier bâtiment."
    )

    def get_sink(self):
        return SiteLoader(self.code)

    def prepare(self):
        for position, (code, name, description) in enumerate(_KINDS):
            # Never overwritten: an administrator can change these words.
            Kind.objects.get_or_create(
                code=code,
                defaults={"name": name, "description": description, "position": position},
            )
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.provider.site_url,
                "license": self.provider.license,
                "note": self.note,
            },
        )
