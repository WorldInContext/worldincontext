"""Invented companies and an invented parliament, for the tests of the API."""

from datetime import date
from decimal import Decimal

from data_bridge import DataProvider, compare
from django_data_coverage.models import Authority
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.economy.companies.pipelines import CompanyPipeline
from worldincontext.economy.companies.records import CompanyRecord, Headquarters, Said


def _between(start, end=None):
    return TemporalRange(start, end or PartialDate.open())


_CREATED, _RENAMED, _MOVED = date(1962, 3, 1), date(1995, 1, 1), date(2004, 9, 1)
_COMPANIES = [
    CompanyRecord(
        key="moulins",
        label="Moulins Durand",
        codes=(("siren", "000000001"),),
        life=_between(_CREATED),
        said=(
            Said(property="name", value="Moulins Durand", valid=_between(_CREATED, _RENAMED)),
            Said(property="name", value="Durand Alimentation", valid=_between(_RENAMED)),
            Said(
                property="activity",
                value="NAFRev2 10.61A",
                label="Meunerie",
                valid=_between(_CREATED),
            ),
            Said(
                property="workforce",
                value="250 à 499",
                number=Decimal(250),
                valid=TemporalRange.whole_year(2020),
            ),
        ),
        headquarters=(
            Headquarters(
                valid=_between(_CREATED, _MOVED),
                country="FR",
                place="Dijon",
                latitude=Decimal("47.3217"),
                longitude=Decimal("5.0414"),
            ),
            Headquarters(
                valid=_between(_MOVED),
                country="FR",
                place="Lyon",
                latitude=Decimal("45.7589"),
                longitude=Decimal("4.8414"),
            ),
        ),
    ),
    CompanyRecord(
        key="werke",
        label="Muster Werke",
        codes=(("wikidata", "Q0"),),
        life=_between(PartialDate.year(1950), PartialDate.year(1985)),
        said=(Said(property="name", value="Muster Werke", valid=_between(PartialDate.unknown())),),
        headquarters=(
            Headquarters(
                valid=_between(PartialDate.unknown()),
                country="DE",
                place="Francfort",
                latitude=Decimal("50.1106"),
                longitude=Decimal("8.6820"),
                is_approximate=True,
            ),
        ),
    ),
]
_INSTITUTIONS = [
    CompanyRecord(
        key="council",
        label="Demonstration council",
        codes=(("wikidata", "Q00"),),
        said=(
            Said(
                property="name",
                value="Demonstration council",
                valid=_between(PartialDate.unknown()),
            ),
            Said(
                property="activity",
                value="Q35749",
                label="parlement",
                valid=_between(PartialDate.unknown()),
            ),
        ),
        life=_between(PartialDate.unknown()),
        headquarters=(
            Headquarters(
                valid=_between(date(1950, 1, 1), date(1999, 7, 1)),
                country="FR",
                place="Ancien palais",
                latitude=Decimal("45.7589"),
                longitude=Decimal("4.8414"),
            ),
            Headquarters(
                valid=_between(date(1999, 7, 1)),
                country="FR",
                place="Nouveau palais",
                latitude=Decimal("48.8567"),
                longitude=Decimal("2.3522"),
            ),
        ),
    ),
]


class _DemoProvider(DataProvider):
    name = "demo_companies"
    display_name = "Demonstration"
    site_url = "https://example.org/"
    publisher = "Demonstration"
    license = "CC0 1.0"
    citation = "Invented companies"


class _DemoCompanies(CompanyPipeline):
    code = "demo-companies"
    name = "Demonstration"
    provider = _DemoProvider()
    authority = Authority.COMMUNITY


class _DemoInstitutions(_DemoCompanies):
    code = "demo-institutions"
    domain = "institutions"


def load_companies():
    _load(_DemoCompanies(), _COMPANIES)
    _load(_DemoInstitutions(), _INSTITUTIONS)


def _load(pipeline, records):
    dataset = pipeline.provider.describe()
    changes = compare({}, pipeline.facts(records, dataset))
    pipeline.prepare()
    _, failures = pipeline.get_sink().apply(changes, {})
    if failures:
        raise ValueError(failures)
    pipeline.finish(dataset)
