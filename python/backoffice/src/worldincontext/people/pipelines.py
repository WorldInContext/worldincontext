"""The sources that describe public figures: who they are, and every office they held.

To add one, write a provider that yields ``PersonRecord`` for a source of OrganizationAtlas, and
a ``PeoplePipeline``. Nothing here is published by the API yet: it is for the back office.
"""

from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_bridge.models import RecordedFact

from worldincontext.providers.assemblee_persons import AssembleePersonsProvider

from .loading import PersonFact, PersonLoader, ensure_roles


class PeoplePipeline(Pipeline):
    #: Whether to load those who hold an office now, or the others.
    in_office = True
    keep_files = 1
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
                yield Fact(key, PersonFact(record.source, record.code, record.digest))

    def prepare(self):
        ensure_roles()

    def get_sink(self):
        return PersonLoader()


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
