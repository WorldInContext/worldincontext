"""The careers of those who lead a country, with invented people."""

from datetime import date

import pytest
from data_bridge import Changes
from django.core.management import call_command
from django_data_coverage.models import Dataset
from django_mandates.models import IdentifierScheme, Office, Person, PersonCode, Role, Term
from django_organizationatlas.models import OrganizationAtlasPerson
from django_organizationatlas.services.person_matches import add_person_code
from django_organizationatlas.services.person_sources import PersonImport
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source
from providerkit.api import ApiError

from worldincontext.politics.people import loading
from worldincontext.politics.people.leaders import items_of_leaders
from worldincontext.politics.people.loading import PersonFact, PersonLoader
from worldincontext.providers.wikidata_leaders import WikidataLeadersProvider

OPEN = PartialDate.open()
SINCE = date(1945, 1, 1)


@pytest.fixture
def leaders(db):
    """Q1 and Q2 lead now, Q3 did, Q4 did long ago, and Q5 is a mayor."""
    source = Source.objects.create(code="s", name="S", publisher="S")
    schemes = {
        key: IdentifierScheme.objects.create(key=key, name=key)
        for key in ("wikidata", "assemblee-nationale")
    }
    people = {}
    for item, role, start, end in [
        ("Q1", "head-of-state", date(2020, 1, 1), OPEN),
        ("Q1", "head-of-government", date(2010, 1, 1), date(2015, 1, 1)),
        ("Q2", "head-of-government", date(2020, 1, 1), OPEN),
        ("Q3", "head-of-state", date(1990, 1, 1), date(2000, 1, 1)),
        ("Q4", "head-of-state", date(1900, 1, 1), date(1910, 1, 1)),
        ("Q5", "mayor", date(2020, 1, 1), OPEN),
    ]:
        if item not in people:
            people[item] = Person.objects.create(name=item)
            PersonCode.objects.create(person=people[item], scheme=schemes["wikidata"], code=item)
        office, _ = Office.objects.get_or_create(
            role=Role.objects.get_or_create(key=role, defaults={"name": role})[0],
            subject_kind="territory",
            subject_key="x",
        )
        valid = TemporalRange(start, end)
        Term.objects.create(person=people[item], office=office, source=source, valid=valid)
    PersonCode.objects.create(
        person=people["Q2"], scheme=schemes["assemblee-nationale"], code="PA2"
    )
    return people


def test_only_the_leaders_without_a_better_source_are_asked_for(leaders):
    assert items_of_leaders(in_office=True, since=SINCE) == {"Q1", "Q2"}
    assert items_of_leaders(in_office=False, since=SINCE) == {"Q3"}

    # The Assembly tells the career of Q2. An import from Wikidata changes nothing for Q1.
    deputy = OrganizationAtlasPerson.objects.create(usual_name="Q2", source="assembly", code="2")
    add_person_code(deputy, "assemblee-nationale", "PA2", source="test")
    known = OrganizationAtlasPerson.objects.create(usual_name="Q1", source="wikidata", code="Q1")
    add_person_code(known, "wikidata", "Q1", source="test")
    assert items_of_leaders(in_office=True, since=SINCE) == {"Q1"}

    # Two rows can turn out to be one person.
    leaders["Q3"].merge_into(leaders["Q1"])
    assert items_of_leaders(in_office=True, since=SINCE) == {"Q1", "Q3"}


def test_a_leader_is_read_again_when_the_career_changes(leaders, monkeypatch):
    statement = {"person": "Q1", "s": "statement/Q1-1", "p": "P39", "o": "Q9"}
    asked, read = [], []

    def ask(provider, session, query):
        asked.append(query)
        return [statement]

    def apply(loader, changes, targets):
        facts = {**changes.updated, **changes.created}
        read.extend(fact.code for fact in facts.values())
        return dict.fromkeys(facts, "atlas-person:1"), {}

    monkeypatch.setattr(WikidataLeadersProvider, "_ask", ask)
    monkeypatch.setattr(PersonLoader, "apply", apply)
    call_command("run_pipeline", "world-leaders")
    call_command("run_pipeline", "world-leaders")
    assert "wd:Q1 wd:Q2 }" in asked[0]
    assert read == ["Q1"]
    assert Dataset.objects.get(code="wikidata").license == "CC0 1.0"
    statement["o"] = "Q8"
    call_command("run_pipeline", "world-leaders")
    assert read == ["Q1", "Q1"]


@pytest.mark.django_db
def test_a_source_that_does_not_answer_is_asked_again_later(monkeypatch):
    """Nobody else is asked for after too many persons in a row without an answer."""
    asked = []

    def read(source, codes):
        for code in codes:
            asked.append(code)
            if code in "01":
                person = OrganizationAtlasPerson.objects.create(
                    usual_name=code, source="w", code=code
                )
                down = ["Roles: down"] if code == "0" else []
                yield code, PersonImport(person, errors=down, unanswered=down)
            else:
                yield code, ApiError("down")

    monkeypatch.setattr(loading, "import_persons", read)
    facts = {
        code: PersonFact(source="w", code=code, known_as=("w", code), digest="")
        for code in "0123456789"
    }
    written, failures = PersonLoader().apply(Changes(created=facts), {})
    # The first one is asked again: a part of the answer is missing.
    assert list(written) == ["1"]
    assert failures["0"] == "Roles: down"
    assert "".join(asked) == "0123456"
    assert set(failures) == set(facts) - {"1"}
