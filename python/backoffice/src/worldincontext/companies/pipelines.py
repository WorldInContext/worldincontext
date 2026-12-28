"""The sources of companies.

To add the register of another country, write a provider that yields ``CompanyRecord`` and a
pipeline of a few lines. If it has its own identifiers, add them to ``CODE_SCHEMES``.
"""

from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_coverage.models import (
    Authority,
    CoverageRecord,
    Dataset,
    Role,
    SourceRule,
    Stage,
)
from django_organizations.loading import (
    CodeFact,
    LifespanFact,
    OrganizationFact,
    OrganizationLoader,
    SiteFact,
    StatementFact,
)
from django_organizations.models import Code, CodeScheme, Property, SiteKind, WantedOrganization
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.companies.records import CODE_SCHEMES, HEADQUARTERS, PROPERTIES
from worldincontext.providers.gleif import GleifProvider
from worldincontext.providers.sirene import SireneProvider
from worldincontext.providers.wikidata_companies import WikidataCompaniesProvider

#: What the map shows together. Another one, such as the institutions, has its own pipelines.
DOMAIN = "companies"
KIND = "organization"
_ALWAYS = TemporalRange(PartialDate.open(), PartialDate.open())


def known_codes(scheme, **filters):
    """The codes of a register found in any source."""
    codes = Code.objects.current().filter(scheme__key=scheme, **filters)
    return set(codes.values_list("code", flat=True))


def wanted_codes(scheme):
    """The companies that an administrator or another import asked for."""
    wanted = WantedOrganization.objects.filter(scheme__key=scheme)
    return set(wanted.values_list("code", flat=True))


class CompanyPipeline(Pipeline):
    authority: Authority
    support = Role.ENRICHMENT
    domain = DOMAIN
    refresh_every = timedelta(days=30)

    def facts(self, records, dataset):
        source = dataset.citation
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            key = record.key
            about = {"organization": key, "source": source}
            yield Fact(key, OrganizationFact(label=record.label, codes=record.codes))
            for scheme, code in record.codes:
                fact = CodeFact(scheme=scheme, code=code, valid=_ALWAYS, **about)
                yield Fact(f"{key}/code/{scheme}/{code}", fact)
            if record.life:
                yield Fact(f"{key}/life", LifespanFact(valid=record.life, **about))
            for said in record.said:
                yield Fact(
                    f"{key}/{said.property}/{said.valid.start}",
                    StatementFact(**vars(said), **about),
                )
            for site in record.headquarters:
                yield Fact(
                    f"{key}/{HEADQUARTERS}/{site.valid.start}",
                    SiteFact(kind=HEADQUARTERS, **vars(site), **about),
                )

    def get_sink(self):
        return OrganizationLoader(self.code)

    def prepare(self):
        for model, names in ((CodeScheme, CODE_SCHEMES), (Property, PROPERTIES)):
            for key, name in names.items():
                model.objects.get_or_create(key=key, defaults={"name": name})
        SiteKind.objects.get_or_create(key=HEADQUARTERS, defaults={"name": "Siège"})

    def finish(self, dataset):
        published, _ = Dataset.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation[:200],
                "source": self.provider.publisher,
                "url": self.provider.site_url,
                "license": self.provider.license,
            },
        )
        # The register as a whole: the companies themselves say when they existed.
        published.replace_coverage(
            [
                CoverageRecord(
                    domain=self.domain,
                    subject_kind="register",
                    stage=Stage.PUBLISHED,
                    subject_key=self.code,
                    is_complete=False,
                )
            ]
        )
        # Never overwritten: an administrator can change this rule.
        SourceRule.objects.get_or_create(
            dataset=published,
            domain=self.domain,
            subject_kind=KIND,
            subject_key="",
            defaults={"authority": self.authority, "support": self.support},
        )


class WikidataCompanies(CompanyPipeline):
    code = "wikidata-companies"
    name = "Sociétés connues, présentes et disparues (Wikidata)"
    provider = WikidataCompaniesProvider()
    authority = Authority.COMMUNITY
    #: The search ranks companies by fame, which moves.
    max_withdrawn_share = 0.3

    def fetch(self, dataset, path):
        # Those already here stay, even if others have become better known.
        items = known_codes("wikidata", origin=self.code) | wanted_codes("wikidata")
        return self.provider.fetch(dataset, path, items=items)


class GleifCompanies(CompanyPipeline):
    code = "gleif-companies"
    name = "Identités des sociétés (GLEIF)"
    provider = GleifProvider()
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    after = (WikidataCompanies.code,)  # It gives most of the LEI to look for.

    def fetch(self, dataset, path):
        leis = known_codes("lei") | wanted_codes("lei")
        return self.provider.fetch(dataset, path, leis=leis)


class SireneCompanies(CompanyPipeline):
    code = "sirene-companies"
    name = "Sociétés françaises et leur historique (Insee, Sirene)"
    provider = SireneProvider()
    # They give the SIREN of companies that are too small to be found otherwise.
    after = (WikidataCompanies.code, GleifCompanies.code)
    authority = Authority.OFFICIAL

    def fetch(self, dataset, path):
        sirens = known_codes("siren") | wanted_codes("siren")
        return self.provider.fetch(dataset, path, sirens=sirens)
