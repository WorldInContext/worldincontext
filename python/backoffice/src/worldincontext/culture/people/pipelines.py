"""The best known people, and the steps of their lives.

To add a source, write a provider that yields ``Fact`` with a ``PersonFact`` or a ``StepFact``,
then a pipeline like this one. ``authority`` says how much to trust it: the source of a country
comes first, then an impartial one, then the others. The model, the API and the application do not
change.
"""

from django_data_coverage.models import Authority

from worldincontext.biographies import People
from worldincontext.providers.bnf import BnfPeopleProvider
from worldincontext.providers.nobel import NobelProvider
from worldincontext.providers.wikidata_people import WikidataPeopleProvider


class WikidataPeople(People):
    code = "wikidata-people"
    name = "Personnalités et leur parcours (Wikidata)"
    provider = WikidataPeopleProvider()
    authority = Authority.COMMUNITY
    note = (
        "Une encyclopédie écrite par des bénévoles, avec les oublis que cela suppose. Les "
        "personnes sont celles dont parlent au moins cinquante Wikipédias : l’Europe et "
        "l’Amérique du Nord y sont mieux décrites que le reste du monde. Beaucoup d’étapes n’ont "
        "pas de date."
    )


class NobelLaureates(People):
    code = "nobel-laureates"
    name = "Lauréats des prix Nobel (Fondation Nobel)"
    provider = NobelProvider()
    authority = Authority.INTERNATIONAL
    # It only says who someone is when nobody else does: it does not write in French.
    last = ("person",)
    note = (
        "Les prix Nobel depuis 1901, par la fondation qui les remet : la date, le motif et "
        "l’établissement où travaillait la personne. Les motifs sont en anglais. Les noms français "
        "des personnes et des villes viennent de Wikidata. Les organisations lauréates n’y sont "
        "pas."
    )


class BnfPeople(People):
    code = "bnf-people"
    name = "Personnes liées à la France (BnF)"
    provider = BnfPeopleProvider()
    authority = Authority.OFFICIAL
    tells = ("person",)
    # A catalogue only calls Louis XIV "Louis": its text is shown beside what the others say.
    last = ("person",)
    note = (
        "Les notices de la Bibliothèque nationale de France, pour les personnes qu’elle rattache "
        "à la France. Elles décrivent un auteur pour un catalogue : une notice peut être très "
        "courte."
    )
