"""The best known discoveries and works, with their authors."""

from datetime import timedelta

from django_data_coverage.models import Authority

from worldincontext.biographies import People
from worldincontext.providers.art_institute import ArtInstituteProvider
from worldincontext.providers.joconde import JocondeProvider
from worldincontext.providers.met_museum import MetMuseumProvider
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


class FrenchMuseumWorks(People):
    code = "joconde-works"
    name = "Œuvres connues des musées de France (Joconde)"
    provider = JocondeProvider()
    authority = Authority.OFFICIAL
    tells = ("creation",)
    refresh_every = timedelta(days=30)
    note = (
        "Le catalogue commun des musées de France, par le ministère de la Culture. Il décrit "
        "plus d’un million d’objets sans dire lesquels sont les plus connus : seuls ceux dont "
        "parlent au moins cinq Wikipédias sont là. Les titres, les auteurs et les mouvements "
        "viennent de Wikidata."
    )


class MetHighlights(People):
    code = "met-highlights"
    name = "Œuvres phares du Metropolitan Museum de New York"
    provider = MetMuseumProvider()
    authority = Authority.OFFICIAL
    tells = ("creation",)
    refresh_every = timedelta(days=30)
    note = (
        "Les œuvres que le musée met lui-même en avant, de toutes les époques et de tous les "
        "continents. Une œuvre absente de Wikidata garde son titre et sa description en "
        "anglais. Le lieu est le musée qui la garde, et non celui où elle a été faite."
    )


class ArtInstituteEssentials(People):
    code = "artic-essentials"
    name = "Œuvres phares de l’Art Institute de Chicago"
    provider = ArtInstituteProvider()
    authority = Authority.OFFICIAL
    tells = ("creation",)
    refresh_every = timedelta(days=30)
    note = (
        "Les quelques centaines d’œuvres que le musée met lui-même en avant. Une œuvre "
        "absente de Wikidata garde son titre et sa description en anglais. Le lieu est le "
        "musée qui la garde, et non celui où elle a été faite."
    )
