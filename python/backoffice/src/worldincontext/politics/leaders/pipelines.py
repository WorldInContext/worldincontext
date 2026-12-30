"""The careers of those who lead the countries, to open them from a country.

The French ones come from the National Assembly: see ``people``. Wikidata tells the others.
"""

from datetime import date, timedelta

from data_bridge import Fact
from django_data_bridge import Pipeline
from django_data_coverage.models import Dataset

from worldincontext.politics.people.loading import PersonFact, PersonLoader, ensure_roles
from worldincontext.providers.wikidata_leaders import WikidataLeadersProvider

from .people import items_of_leaders

#: The careers of those who left before are rarely complete.
_SINCE = date(1945, 1, 1)


class LeadersPipeline(Pipeline):
    provider = WikidataLeadersProvider()
    after: tuple[str, ...] = (
        "wikidata-heads",
        "france-governments",
        "united-states-executives",
        "france-people",
    )
    keep_files = 1
    # Four questions for each person, with a pause between two.
    max_duration = timedelta(hours=6)
    # Someone who leaves office goes from one import to the other. The career stays.
    max_withdrawn_share = 1
    in_office = True

    def fetch(self, dataset, path):
        people = items_of_leaders(in_office=self.in_office, since=_SINCE)
        return self.provider.fetch(dataset, path, people=people)

    def facts(self, records, dataset):
        source = self.provider.source
        for record in records:
            yield Fact(
                record.code,
                PersonFact(
                    source=source,
                    code=record.code,
                    known_as=(source, record.code),
                    digest=record.digest,
                ),
            )

    def prepare(self):
        ensure_roles()

    def get_sink(self):
        return PersonLoader()

    def finish(self, dataset):
        # The credit to show with the roles.
        Dataset.objects.update_or_create(
            code=self.provider.source,
            defaults={
                "name": dataset.citation[:200],
                "source": dataset.publisher,
                "url": self.provider.site_url,
                "license": dataset.license,
            },
        )


class WorldLeaders(LeadersPipeline):
    code = "world-leaders"
    name = "Chefs d'État et de gouvernement en fonction : carrière (Wikidata)"
    refresh_every = timedelta(days=7)


class WorldLeadersPast(LeadersPipeline):
    code = "world-leaders-past"
    name = "Anciens chefs d'État et de gouvernement depuis 1945 : carrière (Wikidata)"
    after = (*LeadersPipeline.after, "france-people-past")
    refresh_every = timedelta(days=30)
    in_office = False
