"""The best known people, and the steps of their lives.

To add a source, write a provider that yields ``Fact`` with a ``PersonFact`` or a ``StepFact``,
then a pipeline like this one. ``authority`` says how much to trust it: the source of a country
comes first, then an impartial one, then the others. The model, the API and the application do not
change.
"""

from datetime import timedelta

from django_biographies.loading import BiographyLoader
from django_biographies.models import Domain
from django_data_bridge import Pipeline
from django_data_coverage.models import Authority, Dataset, SourceRule

from worldincontext.providers.wikidata_people import (
    ARTS,
    LETTERS,
    MUSIC,
    OTHER,
    SCIENCES,
    STAGE,
    WikidataPeopleProvider,
)
from worldincontext.sources import declare_source

#: The domain of the coverage whose rules say which source comes first.
COVERAGE = "biographies"
_DOMAINS = (
    (SCIENCES, "Scientifiques", "Savants, inventeurs, ingénieurs et médecins."),
    (ARTS, "Artistes et architectes", "Peinture, sculpture, architecture, photographie…"),
    (MUSIC, "Musiciens", "Compositeurs, interprètes et chefs d’orchestre."),
    (LETTERS, "Écrivains et philosophes", "Littérature, poésie, philosophie et journalisme."),
    (STAGE, "Cinéma et scène", "Acteurs, cinéastes et danseurs."),
    (OTHER, "Autres personnalités", "Souverains, politiques, religieux, explorateurs, sportifs…"),
)


class People(Pipeline):
    refresh_every = timedelta(days=30)
    keep_files = 1
    authority: str

    def get_sink(self):
        return BiographyLoader(self.code)

    def prepare(self):
        for position, (code, name, description) in enumerate(_DOMAINS):
            # Never overwritten: an administrator can change these words.
            Domain.objects.get_or_create(
                code=code,
                defaults={"name": name, "description": description, "position": position},
            )
        source = declare_source(self)
        dataset, _ = Dataset.objects.get_or_create(
            code=self.code, defaults={"name": source.name, "source": source.publisher}
        )
        SourceRule.objects.get_or_create(
            dataset=dataset,
            domain=COVERAGE,
            subject_kind="person",
            subject_key="",
            defaults={"authority": self.authority},
        )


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
