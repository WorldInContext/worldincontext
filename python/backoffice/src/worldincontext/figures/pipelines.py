"""What the figures of every subject have in common, from their source to the map.

A line adds a source with a provider that yields ``FigureRecord`` and a pipeline that says which
indicator it fills. For the parts of a country, see ``DivisionFigures``.
"""

from collections import defaultdict
from datetime import date, timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_coverage.models import Authority, CoveragePolicy, Role, SourceRule
from django_indicators.loading import ObservationFact, ObservationLoader
from django_indicators.models import IndicatorDisplay, Source

from worldincontext.publication import publish
from worldincontext.territories import (
    CITY,
    DIVISION,
    KIND,
    LEVEL,
    CodesOfTheDay,
    find_country,
    present_limits,
)


class FigurePipeline(Pipeline):
    """The figures of one indicator, from one source, for whole countries."""

    followed_by: tuple[str, ...] = ("source-comparison", "missing-data")
    needs: tuple[str, ...] = ("natural-earth",)
    after: tuple[str, ...] = ("cliopatria",)  # It knows the countries of the past.
    refresh_every: timedelta | None = timedelta(days=7)
    authority: Authority
    support = Role.ENRICHMENT
    #: Moves the source after those with a smaller one, whatever their authority.
    position = 0
    #: The only countries for which the source is official, by code and scheme. Empty for all.
    official_for: tuple[tuple[str, str], ...] = ()
    #: Page that a reader can open to find the figures.
    page: str
    #: The codes of the indicator and of the unit of the figures.
    indicator: str
    unit: str
    level = LEVEL
    #: What the figures are about.
    subject_kind = KIND
    #: Whether a territory without any figure is listed among the missing data.
    is_expected_everywhere = True

    @property
    def levels(self):
        """The levels of the territories that have figures."""
        return (self.level,)

    def get_granularity(self):
        """What ``publish`` needs to know the level of each territory."""
        return self.level

    def facts(self, records, dataset):
        territories = {}
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            country = record.country, record.scheme
            if country not in territories:
                territories[country] = found = find_country(*country)
                if len(found) != 1:
                    yield Rejection(
                        f"country/{record.country}",
                        f"{len(found)} territories have the code {record.country} "
                        f"({record.label}): import the borders first, unless it is a group.",
                    )
            if len(territories[country]) != 1:
                continue
            yield self.to_fact(record, territories[country][0])

    def to_fact(self, record, territory):
        return Fact(
            record.key,
            ObservationFact(
                indicator=self.indicator,
                subject_kind=self.subject_kind,
                subject_key=territory,
                label=record.label,
                unit=self.unit,
                population=record.population,
                valid=record.valid,
                value=record.value,
                status=record.status,
                published_on=record.published_on,
                dimensions=record.dimensions,
            ),
        )

    def get_sink(self):
        return ObservationLoader(self.code)

    def prepare(self):
        self.record_source()

    def record_source(self):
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
        published = publish(Source.objects.get(code=self.code), granularity=self.get_granularity())
        for display in IndicatorDisplay.objects.filter(indicator__code=self.indicator):
            display.refresh_limits()
        # Never overwritten: an administrator can change these rules.
        for level in self.levels:
            CoveragePolicy.objects.get_or_create(
                domain=self.indicator, capability="open_profile", granularity=level
            )
        subjects = {"": ""}
        if self.official_for:
            # A former country is missing if only the present borders were imported.
            subjects = {
                key: code
                for code, scheme in self.official_for
                for key in find_country(code, scheme)
            }
        for subject, code in subjects.items():
            SourceRule.objects.get_or_create(
                dataset=published,
                domain=self.indicator,
                subject_kind=self.subject_kind,
                subject_key=subject,
                defaults={
                    "authority": self.authority,
                    "support": self.support,
                    "position": self.position,
                    "note": code,
                },
            )


class DivisionFigures(FigurePipeline):
    """The parts of one country, such as its regions, from its administration.

    A code is looked up on the day of the figure. The figures that a source gives for a division
    that did not exist yet, or no longer, are set aside.
    """

    authority = Authority.OFFICIAL
    level = DIVISION
    after = ()
    #: The source gives a place its present code in the past too.
    has_present_codes = False
    #: The map of the divisions, for a source that counts the past within the present limits. A
    #: figure is then set aside if the limits were different on its day.
    counted_within_present: str | None = None
    # Large files, published once a year.
    refresh_every: timedelta | None = timedelta(days=30)

    def facts(self, records, dataset):
        schemes, unknown = {}, defaultdict(list)
        limits, elsewhere = None, defaultdict(list)
        if self.counted_within_present:
            limits = present_limits(self.counted_within_present)
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            if record.scheme not in schemes:
                schemes[record.scheme] = CodesOfTheDay(record.scheme)
            day = record.coded_on or record.valid.start.earliest
            found = schemes[record.scheme].find(
                record.country, day, is_present=self.has_present_codes
            )
            if len(found) != 1:
                unknown[record.scheme, record.country, record.label, len(found)].append(day)
            elif limits is not None and day < limits.get(found[0], date.max):
                elsewhere[record.scheme, record.country, record.label].append(day)
            else:
                yield self.to_fact(record, found[0])
        for (scheme, code, label, count), days in unknown.items():
            yield Rejection(
                f"{scheme}/{code}/{count}/{label}",
                f"{count} territories have the code {code} ({label}) on the days of "
                f"{len(days)} figures, from {min(days)} to {max(days)}.",
            )
        for (scheme, code, label), days in elsewhere.items():
            yield Rejection(
                f"{scheme}/{code}/limits",
                f"{code} ({label}) had other limits on the days of {len(days)} figures, from "
                f"{min(days)} to {max(days)}, that the source counts within the present ones.",
            )


class CityFigures(DivisionFigures):
    """The municipalities of one country. There are up to a million figures."""

    level = CITY
    max_duration = timedelta(hours=2)
