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
from django_links.models import Link
from django_organizationatlas.managers.reference import IDENTIFIER_CATEGORY
from django_organizationatlas.models import OrganizationAtlasOrganizationData
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.economy.companies.loading import (
    CodeFact,
    LifespanFact,
    OrganizationFact,
    OrganizationLoader,
    SiteFact,
    StatementFact,
    data_type,
)
from worldincontext.economy.companies.records import CODE_SCHEMES, HEADQUARTERS
from worldincontext.providers.gleif import GleifProvider
from worldincontext.providers.sirene import SireneProvider
from worldincontext.providers.wikidata_companies import WikidataCompaniesProvider
from worldincontext.providers.wikidata_monument_owners import WikidataMonumentOwnersProvider

#: What the map shows together. Another one, such as the institutions, has its own pipelines.
DOMAIN = "companies"
KIND = "organization"
#: The links between the monuments and the organizations. See ``links/monuments``.
_MONUMENT_OWNERS = "wikidata-monument-owners"
_ALWAYS = TemporalRange(PartialDate.open(), PartialDate.open())


def known_codes(scheme, **filters):
    """The codes of a register, found in any source or entered by hand."""
    codes = OrganizationAtlasOrganizationData.objects.active().filter(
        data_type__data_type=scheme, **filters
    )
    return {code.replace(" ", "") for code in codes.values_list("value", flat=True)}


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
                    SiteFact(**vars(site), **about),
                )

    def get_sink(self):
        return OrganizationLoader(self.code)

    def prepare(self):
        # So that an administrator can enter the code of a company to load.
        for scheme in CODE_SCHEMES:
            data_type(scheme, IDENTIFIER_CATEGORY)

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
    after = (_MONUMENT_OWNERS,)

    def fetch(self, dataset, path):
        # Those already here stay, even if others have become better known.
        items = known_codes("wikidata", source=self.code) | known_codes(
            "wikidata", country_code="XX"
        )
        # The companies that own or run a monument, so that it leads to them.
        items |= WikidataMonumentOwnersProvider().companies_among(
            set(
                Link.objects.current()
                .filter(source__code=_MONUMENT_OWNERS, origin__kind="organization")
                .values_list("origin__key", flat=True)
            )
            - items
        )
        return self.provider.fetch(dataset, path, items=items)


class GleifCompanies(CompanyPipeline):
    code = "gleif-companies"
    name = "Identités des sociétés (GLEIF)"
    provider = GleifProvider()
    authority = Authority.INTERNATIONAL
    support = Role.VALIDATION
    after = (WikidataCompanies.code,)  # It gives most of the LEI to look for.

    def fetch(self, dataset, path):
        leis = known_codes("lei")
        return self.provider.fetch(dataset, path, leis=leis)


class SireneCompanies(CompanyPipeline):
    code = "sirene-companies"
    name = "Sociétés françaises et leur historique (Insee, Sirene)"
    provider = SireneProvider()
    # They give the SIREN of companies that are too small to be found otherwise.
    after = (WikidataCompanies.code, GleifCompanies.code)
    authority = Authority.OFFICIAL

    def fetch(self, dataset, path):
        sirens = known_codes("siren")
        return self.provider.fetch(dataset, path, sirens=sirens)
