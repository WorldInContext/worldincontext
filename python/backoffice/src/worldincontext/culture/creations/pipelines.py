"""The best known discoveries and works, with their authors."""

from datetime import timedelta

from django_data_coverage.models import Authority

from worldincontext.biographies import People
from worldincontext.providers.wikidata_creations import WikidataCreationsProvider


class WikidataCreations(People):
    code = "wikidata-creations"
    name = "Découvertes et œuvres, avec leurs auteurs (Wikidata)"
    provider = WikidataCreationsProvider()
    authority = Authority.COMMUNITY
    tells = ("creation",)
    refresh_every = timedelta(days=30)
    note = (
        "Une encyclopédie écrite par des bénévoles. Les œuvres sont celles dont parlent au moins "
        "trente Wikipédias, et les découvertes au moins vingt : l’Europe et l’Amérique du Nord y "
        "sont mieux décrites que le reste du monde. Un film, un livre ou un disque est placé dans "
        "son pays d’origine, et un tableau dans le musée qui le garde aujourd’hui."
    )
