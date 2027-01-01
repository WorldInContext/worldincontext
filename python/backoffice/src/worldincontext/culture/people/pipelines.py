"""The best known people, and the steps of their lives.

To add a source, write a provider that yields ``Fact`` with a ``PersonFact`` or a ``StepFact``,
then a pipeline like this one. ``authority`` says how much to trust it: the source of a country
comes first, then an impartial one, then the others. The model, the API and the application do not
change.
"""

from django_data_coverage.models import Authority

from worldincontext.biographies import People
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
