"""Who owns the media: links from a country to its media, and from an owner to what it owns.

To add the source of another country, write a provider that yields ``LinkRecord`` with the two
kinds below, then a ``MediaPipeline`` of a few lines.
"""

from datetime import timedelta

from worldincontext.links.pipelines import LinkKind, LinkPipeline
from worldincontext.media.records import OWNS, PUBLISHES
from worldincontext.providers.french_media import FrenchMediaProvider
from worldincontext.providers.wikidata_media import WikidataMediaProvider

_KINDS = (
    LinkKind(
        OWNS,
        "Médias",
        "Possède",
        "Appartient à",
        "Tout ou partie, d'après la source : la part est donnée quand elle est connue.",
        60,
    ),
    LinkKind(
        PUBLISHES,
        "Médias",
        "Médias et leurs propriétaires",
        "Pays",
        "Choisissez un média pour voir à qui il appartient.",
        61,
    ),
)


class FrenchMedia(LinkPipeline):
    code = "french-media"
    name = "Propriétaires des médias français (Le Monde diplomatique)"
    provider = FrenchMediaProvider()  # A fixed edition: see the provider for the next one.
    kinds = _KINDS
    note = (
        "État de décembre 2024 : les ventes faites depuis n'y sont pas. Les principaux médias "
        "d'information et leurs principaux actionnaires. Les titres indépendants et la presse "
        "alternative n'y sont pas."
    )


class WikidataMedia(LinkPipeline):
    code = "wikidata-media"
    name = "Propriétaires des médias du monde (Wikidata)"
    provider = WikidataMediaProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = _KINDS
    note = (
        "Une encyclopédie écrite par des bénévoles : un propriétaire peut manquer ou être ancien, "
        "et les dates manquent souvent. Seulement les médias décrits par au moins dix Wikipédias, "
        "et dont un propriétaire est connu."
    )
