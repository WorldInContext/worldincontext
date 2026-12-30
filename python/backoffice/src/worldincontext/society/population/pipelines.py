"""The sources of population. The official one of a country is its reference.

To add the official source of another country, write a provider that yields
``PopulationRecord`` and a pipeline with ``official_for``. For the parts of a country, see
``DivisionPopulation``.
"""

from collections import defaultdict
from datetime import date, timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_coverage.models import Authority, CoveragePolicy, Role, SourceRule
from django_geography_core.models import TerritoryCode
from django_indicators.loading import ObservationFact, ObservationLoader
from django_indicators.models import IndicatorDisplay, Source

from worldincontext.geography.borders.setup import LEVELS
from worldincontext.providers.census import CensusPopulationProvider
from worldincontext.providers.census_divisions_population import CensusDivisionsPopulationProvider
from worldincontext.providers.census_places_population import CensusPlacesPopulationProvider
from worldincontext.providers.destatis import DestatisPopulationProvider
from worldincontext.providers.destatis_divisions import DestatisDivisionsProvider
from worldincontext.providers.destatis_gemeinden import DestatisGemeindenProvider
from worldincontext.providers.insee import InseePopulationProvider
from worldincontext.providers.insee_communes import InseeCommunesProvider
from worldincontext.providers.insee_divisions import InseeDivisionsProvider
from worldincontext.providers.united_nations import UnitedNationsPopulationProvider
from worldincontext.providers.world_bank import WorldBankPopulationProvider
from worldincontext.publication import publish
from worldincontext.society.population.divisions import CodesOfTheDay, present_limits
from worldincontext.society.population.records import ISO, WIKIDATA

KIND = "territory"
LEVEL = "country"
#: Any part of a country: a region or a county.
DIVISION = "division"
#: The smallest ones: a municipality, a city or a village.
CITY = "city"
#: Codes that sources add to ISO 3166-1, for countries that have none on the map.
_ADDED_TO_ISO = {"XKX": ("Q1246", WIKIDATA)}  # Kosovo


def find_country(code, scheme=ISO):
    """Keys of the territories that have a code."""
    if scheme == ISO:
        code, scheme = _ADDED_TO_ISO.get(code, (code, scheme))
    codes = TerritoryCode.objects.current().filter(scheme__key=scheme, code=code)
    return sorted({str(key) for key in codes.values_list("territory_id", flat=True)})


class PopulationPipeline(Pipeline):
    followed_by: tuple[str, ...] = ("source-comparison", "missing-data")
    needs: tuple[str, ...] = ("natural-earth",)
    after: tuple[str, ...] = ("cliopatria",)  # It knows the countries of the past.
    refresh_every: timedelta | None = timedelta(days=7)
    revision = 2  # A figure of 1 January covers the days until the next one.
    authority: Authority
    support = Role.ENRICHMENT
    #: Moves the source after those with a smaller one, whatever their authority.
    position = 0
    #: The only countries for which the source is official, by code and scheme. Empty for all.
    official_for: tuple[tuple[str, str], ...] = ()
    #: Page that a reader can open to find the figures.
    page: str
    # Any other figure about territories follows the same rules. Both exist from the start:
    # see the migrations of worldincontext.configured.
    indicator = "population"
    unit = "person"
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


class InseePopulation(PopulationPipeline):
    code = "insee-population"
    name = "Population de la France (Insee)"
    provider = InseePopulationProvider()
    authority = Authority.OFFICIAL
    official_for = (("FRA", ISO),)
    page = "https://www.insee.fr/fr/statistiques/serie/001641586"


class DestatisPopulation(PopulationPipeline):
    code = "destatis-population"
    name = "Population de l'Allemagne (Destatis)"
    provider = DestatisPopulationProvider()
    authority = Authority.OFFICIAL
    official_for = (("DEU", ISO), ("Q713750", WIKIDATA), ("Q16957", WIKIDATA))
    page = DestatisPopulationProvider.dataset_url


class CensusPopulation(PopulationPipeline):
    code = "census-population"
    name = "Population des États-Unis (Census Bureau)"
    provider = CensusPopulationProvider()
    authority = Authority.OFFICIAL
    official_for = (("USA", ISO),)
    page = CensusPopulationProvider.site_url


class WorldBankPopulation(PopulationPipeline):
    code = "world-bank-population"
    name = "Population de tous les pays (Banque mondiale)"
    provider = WorldBankPopulationProvider()
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = "https://data.worldbank.org/indicator/SP.POP.TOTL"


class UnitedNationsPopulation(PopulationPipeline):
    code = "un-population"
    name = "Population de tous les pays et territoires (ONU)"
    provider = UnitedNationsPopulationProvider()
    refresh_every = None  # The edition is chosen in the provider.
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    # After the World Bank, which prefers the figures of the national offices when it can.
    position = 1
    page = UnitedNationsPopulationProvider.site_url


class DivisionPopulation(PopulationPipeline):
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
    revision = 1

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


class FranceDivisionsPopulation(DivisionPopulation):
    code = "insee-divisions-population"
    name = "Population des régions et départements de France (Insee)"
    provider = InseeDivisionsProvider()
    needs = ("ign-france-divisions",)
    page = "https://www.insee.fr/fr/statistiques/8721456"


class GermanyDivisionsPopulation(DivisionPopulation):
    code = "destatis-divisions-population"
    name = "Population des Länder et Kreise d'Allemagne (Destatis)"
    provider = DestatisDivisionsProvider()
    needs = ("bkg-germany-divisions",)
    page = DestatisDivisionsProvider.documentation_url


class UnitedStatesDivisionsPopulation(DivisionPopulation):
    code = "census-divisions-population"
    name = "Population des États et comtés des États-Unis (Census Bureau)"
    provider = CensusDivisionsPopulationProvider()
    has_present_codes = True
    needs = ("census-united-states-divisions",)
    page = CensusDivisionsPopulationProvider.site_url


class CityPopulation(DivisionPopulation):
    """The municipalities of one country. There are up to a million figures."""

    level = CITY
    max_duration = timedelta(hours=2)


class FranceCommunesPopulation(CityPopulation):
    code = "insee-communes-population"
    name = "Population des communes de France (Insee)"
    provider = InseeCommunesProvider()
    has_present_codes = True
    counted_within_present = LEVELS[3]
    needs = ("ign-france-communes",)
    page = "https://catalogue-donnees.insee.fr/fr/catalogue/recherche/DS_POPULATIONS_HISTORIQUES"


class GermanyGemeindenPopulation(CityPopulation):
    code = "destatis-gemeinden-population"
    name = "Population des Gemeinden d'Allemagne (Destatis)"
    provider = DestatisGemeindenProvider()
    needs = ("bkg-germany-gemeinden",)
    page = DestatisGemeindenProvider.documentation_url


class UnitedStatesPlacesPopulation(CityPopulation):
    code = "census-places-population"
    name = "Population des villes des États-Unis (Census Bureau)"
    provider = CensusPlacesPopulationProvider()
    has_present_codes = True
    needs = ("census-united-states-places",)
    page = CensusPlacesPopulationProvider.site_url
