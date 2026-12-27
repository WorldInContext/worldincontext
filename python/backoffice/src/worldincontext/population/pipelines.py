"""The sources of population. The official one of a country is its reference.

To add the official source of another country, write a provider that yields
``PopulationRecord`` and a pipeline with ``official_for``.
"""

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_coverage.models import Authority, CoveragePolicy, Role, SourceRule
from django_geography_core.models import TerritoryCode
from django_indicators.loading import ObservationFact, ObservationLoader
from django_indicators.models import IndicatorDefinition, Source, Unit

from worldincontext.providers.insee import InseePopulationProvider
from worldincontext.providers.world_bank import WorldBankPopulationProvider
from worldincontext.publication import publish

DOMAIN = "population"
_KIND = "territory"
_LEVEL = "country"


def find_country(code):
    """Keys of the territories that have an ISO 3166-1 alpha-3 code."""
    codes = TerritoryCode.objects.current().filter(scheme__key="iso-3166-1-alpha-3", code=code)
    return sorted({str(key) for key in codes.values_list("territory_id", flat=True)})


class PopulationPipeline(Pipeline):
    followed_by = ("source-comparison",)
    authority: Authority
    support = Role.ENRICHMENT
    #: Code of the only country for which the source is official, or None for all countries.
    official_for: str | None = None
    #: Page that a reader can open to find the figures.
    page: str

    def facts(self, records, dataset):
        territories = {}
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            if record.country not in territories:
                territories[record.country] = found = find_country(record.country)
                if len(found) != 1:
                    yield Rejection(
                        f"country/{record.country}",
                        f"{len(found)} territories have the code {record.country} "
                        f"({record.label}): import the borders first, unless it is a group.",
                    )
            if len(territories[record.country]) != 1:
                continue
            yield Fact(
                record.key,
                ObservationFact(
                    indicator="population",
                    subject_kind=_KIND,
                    subject_key=territories[record.country][0],
                    label=record.label,
                    unit="person",
                    population=record.population,
                    valid=record.valid,
                    value=record.value,
                    status=record.status,
                    published_on=record.published_on,
                ),
            )

    def get_sink(self):
        return ObservationLoader(self.code)

    def prepare(self):
        IndicatorDefinition.objects.get_or_create(
            code="population", defaults={"name": "Population"}
        )
        Unit.objects.get_or_create(code="person", defaults={"name": "Persons"})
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
        published = publish(Source.objects.get(code=self.code), domain=DOMAIN, granularity=_LEVEL)
        # Never overwritten: an administrator can change these rules.
        CoveragePolicy.objects.get_or_create(
            domain=DOMAIN, capability="open_profile", granularity=_LEVEL
        )
        subject = find_country(self.official_for)[0] if self.official_for else ""
        SourceRule.objects.get_or_create(
            dataset=published,
            domain=DOMAIN,
            subject_kind=_KIND,
            subject_key=subject,
            defaults={
                "authority": self.authority,
                "support": self.support,
                "note": self.official_for or "",
            },
        )


class InseePopulation(PopulationPipeline):
    code = "insee-population"
    name = "Population de la France (Insee)"
    provider = InseePopulationProvider()
    authority = Authority.OFFICIAL
    official_for = "FRA"
    page = "https://www.insee.fr/fr/statistiques/serie/001641586"


class WorldBankPopulation(PopulationPipeline):
    code = "world-bank-population"
    name = "Population de tous les pays (Banque mondiale)"
    provider = WorldBankPopulationProvider()
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    page = "https://data.worldbank.org/indicator/SP.POP.TOTL"
