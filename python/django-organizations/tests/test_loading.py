from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pytest
from django_temporal_core import PartialDate, TemporalRange

from django_organizations.loading import (
    CodeFact,
    LifespanFact,
    OrganizationFact,
    OrganizationLoader,
    SiteFact,
    StatementFact,
)
from django_organizations.models import (
    Code,
    CodeScheme,
    Lifespan,
    Organization,
    Property,
    Site,
    SiteKind,
    Statement,
)

pytestmark = pytest.mark.django_db
SINCE_1990 = TemporalRange(date(1990, 1, 1), PartialDate.open())


@dataclass
class Changes:
    """The part of data_bridge.Changes that the loader reads."""

    created: dict = field(default_factory=dict)
    updated: dict = field(default_factory=dict)
    withdrawn: list = field(default_factory=list)


@pytest.fixture(autouse=True)
def vocabulary():
    for key in ("national", "world"):
        CodeScheme.objects.create(key=key, name=key)
    Property.objects.create(key="name", name="Name")
    SiteKind.objects.create(key="headquarters", name="Headquarters")


def company(key, *codes, name="Acme"):
    codes = tuple(codes)
    return {
        key: OrganizationFact(label=name, codes=codes),
        f"{key}/name": StatementFact(
            organization=key, property="name", value=name, valid=SINCE_1990, source="Test"
        ),
        **{
            f"{key}/{scheme}": CodeFact(
                organization=key, scheme=scheme, code=code, valid=SINCE_1990, source="Test"
            )
            for scheme, code in codes
        },
    }


def load(origin, facts):
    written, failures = OrganizationLoader(origin).apply(Changes(created=facts), {})
    assert not failures
    return written


def test_every_kind_of_fact_is_recorded_with_its_origin():
    load(
        "a",
        {
            **company("1", ("national", "001")),
            "1/life": LifespanFact(organization="1", valid=SINCE_1990, source="Test"),
            "1/site": SiteFact(
                organization="1",
                kind="headquarters",
                country="FR",
                latitude=Decimal("48.85"),
                longitude=Decimal("2.35"),
                valid=SINCE_1990,
                source="Test",
            ),
        },
    )
    acme = Organization.objects.get()
    for model in (Code, Lifespan, Statement, Site):
        fact = model.objects.get()
        assert (fact.organization, fact.origin) == (acme, "a")


def test_two_sources_meet_by_a_code_and_keep_their_own_words():
    load("a", company("1", ("national", "001"), name="Acme SA"))
    load("b", company("x", ("national", "001"), ("world", "W1"), name="Acme"))
    # The third source only knows the code that the second one brought.
    load("c", company("y", ("world", "W1"), name="ACME"))
    acme = Organization.objects.get()
    assert {s.origin: s.value for s in acme.statements.all()} == {
        "a": "Acme SA",
        "b": "Acme",
        "c": "ACME",
    }


def test_the_first_known_code_decides():
    load("a", company("1", ("national", "001")) | company("2", ("world", "W2")))
    load("b", company("x", ("national", "001"), ("world", "W2")))
    first = Code.objects.get(origin="a", code="001").organization
    assert Statement.objects.get(origin="b").organization == first


def test_two_entries_of_one_source_are_never_merged():
    load("a", company("1", ("national", "001")))
    written, failures = OrganizationLoader("b").apply(
        Changes(created=company("x", ("national", "001")) | company("y", ("national", "001"))), {}
    )
    assert Organization.objects.count() == 2
    assert written["x"] != written["y"]
    assert len(failures) == 1  # one source cannot give a code twice


def test_a_revision_keeps_the_history_and_a_failure_keeps_the_fact():
    written = load("a", company("1", ("national", "001")))
    renamed = company("1", name="Acme Group")["1/name"]
    unknown = StatementFact(
        organization="1", property="colour", value="red", valid=SINCE_1990, source="Test"
    )
    loader = OrganizationLoader("a")
    again, failures = loader.apply(Changes(updated={"1/name": renamed}), written)
    assert not failures
    assert Statement.objects.current().get().value == "Acme Group"
    assert Statement.objects.count() == 2
    _, failures = loader.apply(Changes(updated={"1/name": unknown}), written | again)
    assert failures == {"1/name": "Unknown property: colour"}
    assert Statement.objects.current().get().value == "Acme Group"


def test_what_was_corrected_by_hand_is_left_alone():
    written = load("a", company("1"))
    Statement.objects.get().correct(value="Right name")
    renamed = company("1", name="Other")["1/name"]
    _, failures = OrganizationLoader("a").apply(Changes(updated={"1/name": renamed}), written)
    assert "by hand" in failures["1/name"]
    assert Statement.objects.current().get().value == "Right name"


def test_an_organization_that_comes_back_keeps_its_identifier():
    written = load("a", company("1"))
    OrganizationLoader("a").apply(Changes(withdrawn=list(written)), written)
    assert not Statement.objects.current().exists()
    assert load("a", company("1"))["1"] == written["1"]


def test_a_source_that_knows_two_codes_links_what_was_recorded_apart():
    load("a", company("1", ("national", "001")))
    load("b", company("x", ("world", "W1")))
    load("c", company("y", ("national", "001"), ("world", "W1")))
    first, second = (Code.objects.get(origin=origin).organization for origin in "ab")
    assert (first.same_as, second.same_as) == (None, first)
    # Later sources find the first one by any of the codes.
    load("d", company("z", ("world", "W1")))
    assert Statement.objects.get(origin="d").organization == first


def test_a_code_that_is_learned_later_links_too():
    written = load("a", company("1", ("national", "001")))
    load("b", company("x", ("world", "W1")))
    both = OrganizationFact(label="Acme", codes=(("national", "001"), ("world", "W1")))
    again, failures = OrganizationLoader("a").apply(Changes(updated={"1": both}), written)
    assert not failures
    assert again["1"] == written["1"]
    assert Organization.objects.get(same_as__isnull=False).codes.get().origin == "b"


def test_two_organizations_that_a_source_tells_apart_are_not_linked():
    load("a", company("1", ("national", "001")) | company("2", ("world", "W1")))
    load("c", company("y", ("national", "001"), ("world", "W1")))
    assert not Organization.objects.filter(same_as__isnull=False).exists()
