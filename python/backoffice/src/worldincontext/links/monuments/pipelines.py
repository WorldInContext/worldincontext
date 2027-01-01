"""The companies and the other organizations that own, run, built or sponsor a monument.

To add a source, write a provider that yields ``LinkRecord`` with the kinds below, then a
``LinkPipeline`` of a few lines. An organization is known by its Wikidata item: this is what leads
to its page among the companies.
"""

import re
from datetime import timedelta

from django_heritage.models import Site
from django_infrastructures.models import Infrastructure

from worldincontext.links.pipelines import LinkKind, LinkPipeline
from worldincontext.links.records import (
    BUILT_MONUMENT,
    OWNS_MONUMENT,
    RUNS_MONUMENT,
    SPONSORS_MONUMENT,
)
from worldincontext.providers.french_monuments import NationalMonumentManagerProvider
from worldincontext.providers.wikidata_monument_owners import WikidataMonumentOwnersProvider

THEME = "Monuments"
_RUNS = LinkKind(
    RUNS_MONUMENT,
    THEME,
    "Gère ces monuments",
    "Géré par",
    "L'exploitant accueille les visiteurs et entretient le lieu. Il n'en est pas toujours le "
    "propriétaire.",
    71,
)
_ITEM = re.compile(r"Q[1-9]\d*")


class NationalMonumentManager(LinkPipeline):
    code = "french-national-monument-manager"
    name = "Gestion des monuments nationaux de France (ministère de la Culture)"
    provider = NationalMonumentManagerProvider()
    kinds = (_RUNS,)
    note = (
        "Les monuments dont le Centre des monuments nationaux publie la fréquentation. La source "
        "ne dit pas depuis quand il les gère. Pour une cathédrale, seulement les parties citées."
    )


class WikidataMonumentOwners(LinkPipeline):
    code = "wikidata-monument-owners"
    name = "Propriétaires et gestionnaires des monuments et des musées (Wikidata)"
    provider = WikidataMonumentOwnersProvider()
    after = (
        *LinkPipeline.after,
        NationalMonumentManager.code,  # It names the public body, and the first name stays.
        "wikidata-heritage",
        "wikidata-monuments",
        "french-national-monuments",
        "french-museums",
    )
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        LinkKind(
            OWNS_MONUMENT,
            THEME,
            "Possède ces monuments",
            "Appartient à",
            "Tout ou partie. Les personnes et les familles ne sont jamais données.",
            70,
        ),
        _RUNS,
        LinkKind(
            BUILT_MONUMENT,
            THEME,
            "A construit ces monuments",
            "Construit par",
            "L'entreprise de travaux, pas l'architecte.",
            72,
        ),
        LinkKind(SPONSORS_MONUMENT, THEME, "Parraine ces monuments", "Parrainé par", "", 73),
    )
    note = (
        "Une encyclopédie écrite par des bénévoles : la plupart des monuments n'ont pas de "
        "propriétaire connu ici, et un changement récent peut manquer. Les dates manquent souvent. "
        "Un propriétaire privé qui est une personne ou une famille n'est pas donné."
    )

    def fetch(self, dataset, path):
        pages = Site.objects.current().values_list("url", flat=True)
        places = Infrastructure.objects.current().filter(
            category__kind__code__in=("monuments", "museums")
        )
        codes = set(places.values_list("code", flat=True))
        items = {code for code in codes if _ITEM.fullmatch(code)}
        return self.provider.fetch(
            dataset,
            path,
            monuments=items | {page.rpartition("/")[2] for page in pages if "wikidata.org" in page},
            museums=codes - items,
        )
