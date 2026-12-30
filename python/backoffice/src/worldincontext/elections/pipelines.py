"""The sources of elections and referendums, country by country.

To add a country, write a provider that yields ``ElectionRecord`` then their ``ResultRecord``,
and an ``ElectionPipeline`` of a few lines. The model, the API and the map do not change.
"""

from collections import defaultdict
from datetime import timedelta

from data_bridge import Fact, Rejection
from django.db.models import Q
from django_data_bridge import Pipeline
from django_elections.loading import ElectionFact, ElectionLoader, ResultFact
from django_elections.models import Source
from django_geography_core.models import TerritoryRelation

from worldincontext.borders.setup import LEVELS
from worldincontext.elections.records import ElectionRecord, add_up
from worldincontext.population.divisions import CodesOfTheDay
from worldincontext.population.pipelines import find_country
from worldincontext.population.records import ISO
from worldincontext.providers.french_elections import FrenchElectionsProvider
from worldincontext.providers.french_referendums import FrenchReferendumsProvider

KIND = "territory"


class ElectionPipeline(Pipeline):
    #: Page that a reader can open to find the results.
    page: str
    #: What a reader must know to understand this source.
    note = ""
    #: The map whose territories are added up to have the results of those that they are part of,
    #: such as the departments for the regions. None if the source gives every level.
    added_up: str | None = None

    def get_sink(self):
        return ElectionLoader(self.code)

    def prepare(self):
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.page,
                "license": self.provider.license,
                "note": self.note,
            },
        )

    def facts(self, records, dataset):
        self.schemes, self.countries = {}, {}
        unknown, known = defaultdict(list), {}
        parts = defaultdict(dict)
        for record in records:
            if isinstance(record, Rejection):
                yield record
            elif isinstance(record, ElectionRecord):
                found = self._find(record.scheme, record.place, record.held_on)
                if len(found) != 1:
                    unknown[record.scheme, record.place, record.name, len(found)].append(
                        record.code
                    )
                    continue
                known[record.code] = record
                parts[record.code][found[0]] = None  # The whole is never added up.
                yield Fact(f"election/{record.code}", _election(record, found[0]))
            elif record.election in known:
                found = self._find(record.scheme, record.place, known[record.election].held_on)
                if len(found) != 1:
                    unknown[record.scheme, record.place, record.label, len(found)].append(
                        record.election
                    )
                    continue
                result = _result(record, found[0])
                parts[record.election][found[0]] = result
                yield Fact(f"result/{record.election}/{record.scheme}/{record.place}", result)
        if self.added_up:
            for code, results in parts.items():
                yield from self._add_up(known[code], results)
        for (scheme, place, label, count), elections in unknown.items():
            yield Rejection(
                f"{scheme}/{place}/{label}",
                f"{count} territories have the code {place} ({label}) on the day of "
                f"{len(elections)} elections, such as {elections[0]}.",
            )

    def _find(self, scheme, place, day):
        if scheme == ISO:  # Only dated from today's borders on, but a country keeps its code.
            if place not in self.countries:
                self.countries[place] = find_country(place)
            return self.countries[place]
        if scheme not in self.schemes:
            self.schemes[scheme] = CodesOfTheDay(scheme)
        return self.schemes[scheme].find(place, day)

    def _add_up(self, election, results):
        """The results of the territories whose parts all have one."""
        members, labels = defaultdict(set), {}
        day = election.held_on
        relations = TerritoryRelation.objects.current().filter(
            Q(valid_from_earliest__isnull=True) | Q(valid_from_earliest__lte=day),
            Q(valid_to_latest__isnull=True) | Q(valid_to_latest__gt=day),
            type__key="part-of",
            perspective__key=self.added_up,
        )
        for part, whole, label in relations.values_list("subject_id", "object_id", "object__label"):
            members[str(whole)].add(str(part))
            labels[str(whole)] = label
        for whole, keys in members.items():
            if whole in results or not all(results.get(key) for key in keys):
                continue
            yield Fact(
                f"result/{election.code}/sum/{whole}",
                ResultFact(
                    election=election.code,
                    place_kind=KIND,
                    place_key=whole,
                    label=labels[whole],
                    **add_up([results[key] for key in sorted(keys)]),
                ),
            )


def _election(record, territory):
    values = {name: v for name, v in vars(record).items() if name not in ("place", "scheme")}
    return ElectionFact(place_kind=KIND, place_key=territory, **values)


def _result(record, territory):
    values = {name: v for name, v in vars(record).items() if name not in ("place", "scheme")}
    return ResultFact(place_kind=KIND, place_key=territory, **values)


class FrenchElectionPipeline(ElectionPipeline):
    needs = ("ign-france-divisions",)
    after = ("ign-france-communes",)
    added_up = LEVELS[2]


class FrenchReferendums(FrenchElectionPipeline):
    code = "french-referendums"
    name = "Référendums en France depuis 1992 (ministère de l'Intérieur)"
    provider = FrenchReferendumsProvider()
    page = FrenchReferendumsProvider.site_url
    note = (
        "Résultats transmis par les préfectures au ministère. Ils peuvent différer un peu de "
        "ceux que le Conseil constitutionnel a proclamés."
    )


class _AggregatedElections(FrenchElectionPipeline):
    page = FrenchElectionsProvider.site_url
    refresh_every = timedelta(days=30)
    keep_files = 2
    note = (
        "Résultats du ministère de l'Intérieur, bureau de vote par bureau de vote, additionnés "
        "ici. Ils peuvent différer un peu des résultats proclamés."
    )


class FrenchPresidentialElections(_AggregatedElections):
    code = "french-presidential-elections"
    name = "Élections présidentielles en France depuis 2002 (ministère de l'Intérieur)"
    provider = FrenchElectionsProvider("pres")


class FrenchParliamentElections(_AggregatedElections):
    code = "french-parliament-elections"
    name = "Élections législatives en France depuis 2002 (ministère de l'Intérieur)"
    provider = FrenchElectionsProvider("legi")


class FrenchEuropeanElections(_AggregatedElections):
    code = "french-european-elections"
    name = "Élections européennes en France depuis 1999 (ministère de l'Intérieur)"
    provider = FrenchElectionsProvider("euro")


class FrenchRegionalElections(_AggregatedElections):
    code = "french-regional-elections"
    name = "Élections régionales en France depuis 2004 (ministère de l'Intérieur)"
    provider = FrenchElectionsProvider("regi")


class FrenchDepartmentElections(_AggregatedElections):
    code = "french-department-elections"
    name = (
        "Élections cantonales et départementales en France depuis 2001 (ministère de l'Intérieur)"
    )
    provider = FrenchElectionsProvider("cant", "dpmt")
