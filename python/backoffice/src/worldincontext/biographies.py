"""What the imports of people, and of what they made, have in common."""

from datetime import timedelta

from django_biographies.loading import BiographyLoader
from django_biographies.models import Domain
from django_data_bridge import Pipeline
from django_data_coverage.models import Authority, Dataset, SourceRule

from worldincontext.providers.wikidata_people import ARTS, LETTERS, MUSIC, OTHER, SCIENCES, STAGE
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


#: From the one to trust first, as in people.sql.
_TRUST = [Authority.OFFICIAL, Authority.INTERNATIONAL, Authority.COMMUNITY]


def best_told(model, kind):
    """The published ``Person`` or ``Creation`` of each code, by the source to trust first.

    ``kind`` is the one of its rules: `person` or `creation`.
    """
    rules = {
        code: (position is None, position or 0, _TRUST.index(trust) if trust in _TRUST else 3)
        for code, position, trust in SourceRule.objects.filter(
            domain=COVERAGE, subject_kind=kind, subject_key=""
        ).values_list("dataset__code", "position", "authority")
    }

    def order(record):
        return (*rules.get(record.source.code, (True, 0, 3)), record.source.code)

    known = model.objects.current().filter(source__is_published=True).select_related("source")
    # The best one is written last, over the others.
    return {record.code: record for record in sorted(known, key=order, reverse=True)}


class People(Pipeline):
    """``authority`` says how much to trust the source."""

    refresh_every = timedelta(days=30)
    keep_files = 1
    authority: str
    #: What the source tells, each with its own rule: ``person``, ``step`` or ``creation``.
    tells: tuple[str, ...] = ("person", "step")
    #: For those where the source comes after every other one.
    last: tuple[str, ...] = ()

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
        for kind in self.tells:
            SourceRule.objects.get_or_create(
                dataset=dataset,
                domain=COVERAGE,
                subject_kind=kind,
                subject_key="",
                defaults={"authority": self.authority, "position": int(kind in self.last)},
            )
