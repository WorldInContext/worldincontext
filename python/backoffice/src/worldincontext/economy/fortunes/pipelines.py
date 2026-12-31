"""The largest fortunes: links from a country to a person, and from a person to their companies.

To add a source, write a provider that yields ``LinkRecord`` with the kinds below, then a
``LinkPipeline`` of a few lines. A person who has the same key in two sources is one party.
"""

import re
from datetime import timedelta

from django_links.models import Link

from worldincontext.links.pipelines import OWNERSHIP, LinkKind, LinkPipeline
from worldincontext.links.records import FORTUNE, FOUNDED, LEADS, PERSON, RANKED
from worldincontext.providers.wikidata_fortunes import WikidataFortunesProvider
from worldincontext.providers.wikipedia_fortunes import WikipediaFortunesProvider

THEME = "Fortunes"
_FORTUNE = LinkKind(
    FORTUNE,
    THEME,
    "Plus grosses fortunes",
    "Fortune estimée",
    "Une estimation, pas une déclaration : elle suit surtout le cours des actions. Chacune a son "
    "année.",
    45,
    "USD",
    keeps_each_last=True,
)
_ITEM = re.compile(r"Q\d+")


class WikipediaFortunes(LinkPipeline):
    code = "largest-fortunes"
    name = "Dix premières fortunes du monde, chaque année depuis 1987 (Wikipédia, d'après Forbes)"
    provider = WikipediaFortunesProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        _FORTUNE,
        LinkKind(
            RANKED,
            THEME,
            "Classement mondial",
            "Fortunes de l'année",
            "Les dix premières de la liste que Forbes publie chaque mois de mars.",
            46,
            "USD",
        ),
    )
    note = (
        "En dollars de l'année. Seulement les dix premières fortunes du monde, estimées par le "
        "magazine Forbes et recopiées par des bénévoles. Les souverains et les dictateurs n'y "
        "sont pas. Les années 1988 et 1989 manquent."
    )


class WikidataFortunes(LinkPipeline):
    code = "wikidata-fortunes"
    name = "Fortunes d'au moins un milliard de dollars, et sociétés liées (Wikidata)"
    provider = WikidataFortunesProvider()
    after = (*LinkPipeline.after, WikipediaFortunes.code)
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        _FORTUNE,
        OWNERSHIP,
        LinkKind(
            FOUNDED,
            THEME,
            "A fondé",
            "Fondée par",
            "Seule ou avec d'autres personnes. La période est celle de l'organisation.",
            62,
        ),
        LinkKind(LEADS, THEME, "Dirige", "Dirigée par", "", 63),
    )
    note = (
        "Une encyclopédie écrite par des bénévoles : beaucoup de fortunes manquent, surtout hors "
        "des États-Unis, et l'ordre n'est donc pas un classement. Seulement les estimations "
        "datées, avec une source, de personnes décrites par au moins cinq Wikipédias."
    )

    def fetch(self, dataset, path):
        ranked = Link.objects.current().filter(kind__code=RANKED, origin__kind=PERSON)
        people = set(ranked.values_list("origin__key", flat=True))
        return self.provider.fetch(dataset, path, people={p for p in people if _ITEM.fullmatch(p)})
