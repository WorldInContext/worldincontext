"""The sources that describe public figures: who they are, and every office they held.

To add one, write a provider that yields ``PersonRecord`` for a source of OrganizationAtlas, and
a ``PeoplePipeline``. The API only publishes the roles and their dates. Everything else of a
person is for the back office.
"""

from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_bridge.models import RecordedFact
from django_data_coverage.models import Dataset

from worldincontext.providers.assemblee_persons import AssembleePersonsProvider
from worldincontext.providers.senat import CHAMBER as SENATE
from worldincontext.providers.senat_persons import SenatPersonsProvider
from worldincontext.providers.wikidata_persons import WikidataPersonsProvider

from .loading import CodeFact, CodeLoader, PersonFact, PersonLoader, ensure_roles
from .registers import known_codes, recognise


class PeoplePipeline(Pipeline):
    #: Whether to load those who hold an office now, or the others.
    in_office = True
    keep_files = 1
    revision = 2  # The code used in the votes
    # A long career has hundreds of roles, each with its dates.
    max_duration = timedelta(hours=2)

    def facts(self, records, dataset):
        # Those who left office are still followed: that is how their last day gets recorded.
        followed = set(
            RecordedFact.objects.filter(pipeline__code=self.code).values_list("key", flat=True)
        )
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            key = f"{record.source}/{record.code}"
            if record.in_office == self.in_office or key in followed:
                yield Fact(
                    key, PersonFact(record.source, record.code, record.digest, record.known_as)
                )

    def prepare(self):
        ensure_roles()

    def get_sink(self):
        return PersonLoader()

    def finish(self, dataset):
        _credit(self.provider, dataset)


class FrancePeople(PeoplePipeline):
    code = "france-people"
    name = "Députés, sénateurs et ministres en fonction : identité et carrière"
    provider = AssembleePersonsProvider()
    refresh_every = timedelta(days=1)


class FrancePeoplePast(PeoplePipeline):
    """Once is enough: the past hardly changes, and those elected again join ``france-people``."""

    code = "france-people-past"
    name = "Anciens députés, sénateurs et ministres depuis 1997 : identité et carrière"
    provider = AssembleePersonsProvider()
    in_office = False


class FranceSenators(Pipeline):
    """Leads from the votes of the Senate to the careers, which come from the Assembly."""

    code = "france-senators"
    name = "Codes des sénateurs, pour relier leurs votes à leur carrière"
    provider = SenatPersonsProvider()
    after = (FrancePeople.code, FrancePeoplePast.code)
    refresh_every = timedelta(days=1)
    keep_files = 1

    def facts(self, records, dataset):
        for code, person in recognise(records).items():
            yield Fact(code, CodeFact(person, SENATE, code))

    def get_sink(self):
        return CodeLoader()


class PeopleStudies(Pipeline):
    """Reads in Wikidata those whose studies it knows, among the persons already here."""

    code = "people-studies"
    name = "Études des personnes (Wikidata)"
    provider = WikidataPersonsProvider()
    after = (FrancePeople.code, FrancePeoplePast.code, FranceSenators.code)
    refresh_every = timedelta(days=7)
    keep_files = 1
    # Wikidata wants a pause between two questions, and there are four for each person.
    max_duration = timedelta(hours=6)

    def fetch(self, dataset, path):
        return self.provider.fetch(dataset, path, codes=known_codes(self.provider.registers))

    def facts(self, records, dataset):
        for record in records:
            yield Fact(
                f"{record.source}/{record.code}",
                PersonFact(record.source, record.code, record.digest),
            )

    def prepare(self):
        ensure_roles()

    def get_sink(self):
        return PersonLoader()

    def finish(self, dataset):
        _credit(self.provider, dataset)


def _credit(provider, dataset):
    """What to show with the roles of a source."""
    Dataset.objects.update_or_create(
        code=provider.source,
        defaults={
            "name": dataset.citation[:200],
            "source": dataset.publisher,
            "url": provider.site_url,
            "license": dataset.license,
        },
    )
