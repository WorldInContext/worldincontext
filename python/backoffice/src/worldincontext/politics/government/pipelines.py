"""The sources that say who governs.

To add one, write a provider that yields ``OfficeRecord`` and a ``GovernmentPipeline``. To add
a country whose places have their own codes, add their schemes to ``places.LEVELS`` too.
"""

from datetime import timedelta

from data_bridge import Fact, Rejection
from django.utils import timezone
from django_data_bridge import Pipeline
from django_data_bridge.models import RecordedFact
from django_data_coverage.models import Authority, Role
from django_mandates.loading import TermFact, TermLoader
from django_mandates.models import Source, Term
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.french_governments import FrenchGovernmentsProvider
from worldincontext.providers.rne import RneLocalExecutivesProvider, RneMayorsProvider
from worldincontext.providers.us_executives import UsExecutivesProvider
from worldincontext.providers.wikidata_government import (
    PLACE_PROPERTIES,
    WikidataHeadsProvider,
    WikidataMinistersProvider,
)

from .official import ended_by, in_office_officially
from .places import COUNTRY, EXECUTIVES, Places
from .publication import KIND, publish
from .records import EXECUTIVE
from .setup import ROLES, ensure_vocabulary
from .timeline import between, settle

_BATCH = 500
#: How many unknown places a problem names.
_EXAMPLES = 20


class GovernmentPipeline(Pipeline):
    needs = ("natural-earth",)
    after: tuple[str, ...] = (
        "cliopatria",
        "wikidata-names",
        "ign-france-divisions",
        "bkg-germany-divisions",
        "census-united-states-divisions",
        "ign-france-communes",
        "bkg-germany-gemeinden",
        "census-united-states-places",
    )
    refresh_every = timedelta(days=7)
    # Ends and successors move every week, and elections replace a third of the mayors at once.
    max_withdrawn_share = 0.3
    authority = Authority.COMMUNITY
    support = Role.ENRICHMENT
    #: Page that a reader can open to check who held an office.
    page: str

    def facts(self, records, dataset):
        places, usable = Places(), []
        lost, today = {}, timezone.localdate()
        for record in records:
            if isinstance(record, Rejection):
                yield record
            elif places.having(record.scheme, record.code):
                usable.append(record)
            else:
                lost.setdefault(record.scheme, {})[record.code] = record.label
        # One problem for all of them: the towns of a country are often not imported yet.
        for scheme, names in lost.items():
            some = ", ".join(f"{code} ({names[code]})" for code in sorted(names)[:_EXAMPLES])
            yield Rejection(
                f"place/{scheme}",
                f"No territory has these {len(names)} codes of {scheme}: import their borders "
                f"first. For example: {some}.",
            )
        said, official = set(), {}
        if self.authority != Authority.OFFICIAL:
            official = in_office_officially()
        for settled in settle(usable, today=today):
            if isinstance(settled, Rejection):
                yield settled
                continue
            record, valid = settled
            found = places.at(record.scheme, record.code, valid)
            if len(found) != 1:
                yield Rejection(
                    record.key,
                    f"{len(found)} territories had the code {record.code} of {record.scheme} "
                    f"during the term of {record.person}.",
                )
                continue
            (territory,) = found
            role = record.role
            if role == EXECUTIVE:
                role = EXECUTIVES[places.level(territory)]
            elif role == "head-of-state" and places.level(territory) != COUNTRY:
                continue  # Wikidata repeats the king of a country for some of its provinces.
            # Two codes can lead to the same place.
            if (key := f"{territory}/{role}/{record.key}") in said:
                continue
            said.add(key)
            name, _, is_shared = ROLES[role]
            if successor := official.get((role, str(territory))):
                valid = ended_by(successor, record.person, valid)
            yield Fact(
                key,
                TermFact(
                    role=role,
                    subject_kind=KIND,
                    subject_key=str(territory),
                    office_name=f"{name} : {places.names[territory]}",
                    is_shared=is_shared,
                    person=record.person,
                    given_name=record.given_name,
                    family_name=record.family_name,
                    codes=record.codes,
                    valid=valid,
                    title=record.title,
                    end_reason=record.end_reason,
                    evidence=record.evidence,
                ),
            )

    def get_sink(self):
        return TermLoader(self.code)

    def prepare(self):
        ensure_vocabulary()
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.page,
                "license": self.provider.license,
            },
        )

    def finish(self, dataset):
        source = Source.objects.get(code=self.code)
        publish(source, authority=self.authority, support=self.support)


class ListOfTheDay(GovernmentPipeline):
    """A source that only lists who is in office now.

    Someone who is no longer in the list has left. The term is kept, with an end: when the next
    person started, or some day between the two editions.
    """

    authority = Authority.OFFICIAL
    # The borders of the towns may not be imported yet: that is one problem to read, and not a
    # broken source. The next refresh finds them.
    max_set_aside_share = 1

    def facts(self, records, dataset):
        listed, successors = set(), {}
        for item in super().facts(records, dataset):
            listed.add(item.key)
            if isinstance(item, Fact):
                fact = item.payload
                successors[fact.role, fact.subject_key] = fact.valid.start
            yield item
        if successors:  # Otherwise the source is empty, or no place is known: nobody has left.
            yield from self._gone(listed, successors)

    def _gone(self, listed, successors):
        recorded = RecordedFact.objects.filter(pipeline__code=self.code)
        gone = {
            int(target): key
            for key, target in recorded.values_list("key", "target")
            if key not in listed
        }
        pks, today = sorted(gone), timezone.localdate()
        for first in range(0, len(pks), _BATCH):
            terms = Term.objects.current().filter(pk__in=pks[first : first + _BATCH])
            for term in terms.select_related("office__role", "person"):
                fact = TermFact.from_term(term)
                if term.valid.end == PartialDate.open():
                    start = term.valid.start
                    following = successors.get((fact.role, fact.subject_key))
                    if following and following.earliest > start.latest:
                        end = following
                    else:
                        end = between(max(start.earliest, term.known_from.date()), today)
                    fact = TermFact.from_term(term, valid=TemporalRange(start, end))
                yield Fact(gone[term.pk], fact)


class FranceMayors(ListOfTheDay):
    code = "france-mayors"
    name = "Maires de France (Répertoire national des élus)"
    provider = RneMayorsProvider()
    page = RneMayorsProvider.site_url


class FranceLocalExecutives(ListOfTheDay):
    code = "france-local-executives"
    name = "Présidents de région et de département (Répertoire national des élus)"
    provider = RneLocalExecutivesProvider()
    page = RneLocalExecutivesProvider.site_url


class FranceGovernments(GovernmentPipeline):
    code = "france-governments"
    name = "Gouvernements de la Ve République, jusqu'en 2024 (data.gouv.fr)"
    provider = FrenchGovernmentsProvider()
    page = FrenchGovernmentsProvider.site_url


class UnitedStatesExecutives(GovernmentPipeline):
    code = "united-states-executives"
    name = "Présidents et vice-présidents des États-Unis depuis 1789"
    provider = UsExecutivesProvider()
    page = UsExecutivesProvider.site_url


class WikidataHeads(GovernmentPipeline):
    """Heads of state, of government, of regions and mayors, for every place with a code."""

    code = "wikidata-heads"
    revision = 2  # The codes of the French deputies
    after = (*GovernmentPipeline.after, FranceMayors.code, FranceLocalExecutives.code)
    name = "Dirigeants et maires de tous les pays (Wikidata)"
    provider = WikidataHeadsProvider()
    page = WikidataHeadsProvider.site_url

    def fetch(self, dataset, path):
        places = Places()
        return self.provider.fetch(
            dataset,
            path,
            items=places.codes("wikidata"),
            schemes=sorted(places.schemes() & PLACE_PROPERTIES.keys()),
        )


class WikidataMinisters(GovernmentPipeline):
    """The members of the governments of every country and region with a Wikidata item."""

    code = "wikidata-ministers"
    revision = 2  # The codes of the French deputies
    name = "Ministres de tous les pays (Wikidata)"
    provider = WikidataMinistersProvider()
    page = WikidataMinistersProvider.site_url

    def fetch(self, dataset, path):
        return self.provider.fetch(dataset, path, items=Places().codes("wikidata"))
