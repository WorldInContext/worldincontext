from dataclasses import replace
from datetime import date

import pytest
from council.data import ADA, BEN, IN_CHAMBER, ballot, changes, facts, load
from django.db import models as django_models
from django_temporal_core.models import Source

from django_parliament.loading import (
    CastVote,
    GroupFact,
    ParliamentLoader,
    Person,
    PersonFact,
    SittingFact,
    Step,
    StepsFact,
    TextFact,
)
from django_parliament.models import (
    AgendaItem,
    Ballot,
    Chamber,
    Declaration,
    Group,
    Interest,
    Participant,
    Sitting,
    Speech,
    Text,
    Vote,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def written():
    written, failures = load()
    assert not failures and written.keys() == facts().keys()
    return written


def apply(targets, **parts):
    return ParliamentLoader("demo-minutes").apply(changes(**parts), targets)


def test_facts_are_recorded_whatever_their_order(written):
    vote = Vote.objects.get(participant__name="Cleo")
    assert (vote.position, vote.by_proxy, vote.group.name) == ("against", True, "Blues")
    assert vote.ballot.sitting.title == "First sitting (demo)"
    assert vote.ballot.text == AgendaItem.objects.get(position=1).text
    assert AgendaItem.objects.get(position=2).text is None
    assert list(Speech.objects.values_list("participant__name", flat=True)) == [None, "Ada"]


def test_a_corrected_ballot_keeps_the_former_one_with_its_votes(written):
    corrected = ballot(votes_for=2, abstentions=0, votes=(CastVote(BEN, "for", "red"),))
    again, failures = apply(written, updated={"ballot": corrected})
    assert not failures and again["ballot"] != written["ballot"]
    former, current = Ballot.objects.filter(code="b1").order_by("pk")
    assert former.record_id == current.record_id
    assert former.known_to == current.known_from and current.known_to is None
    assert (former.votes.count(), current.votes.count()) == (3, 1)


def test_a_ballot_retracted_by_hand_is_left_alone(written):
    Ballot.objects.get(code="b1").retract()
    _, failures = apply(written, updated={"ballot": ballot(title="Other")})
    assert "by hand" in failures["ballot"]


def test_one_unusable_fact_does_not_stop_the_others(written):
    unknown = ballot(code="b3", votes=(CastVote(ADA, "for", "green"),))
    new, failures = apply({}, created={"bad": unknown, "good": ballot(code="b4")})
    assert failures == {"bad": "Unknown group: green"} and list(new) == ["good"]
    assert not Ballot.objects.filter(code="b3").exists()


def test_a_ballot_does_not_need_its_sitting_nor_its_text(written):
    new, failures = apply({}, created={"b": ballot(code="b5", sitting="?", text="?")})
    assert not failures
    row = Ballot.objects.get(code="b5")
    assert row.sitting is None and row.text is None


def test_a_sitting_is_replaced_with_its_agenda(written):
    moved = SittingFact(**IN_CHAMBER, code="s1", starts_at=facts()["sitting"].starts_at)
    apply(written, updated={"sitting": moved})
    assert Sitting.objects.get(code="s1").title == ""
    assert not AgendaItem.objects.exists()
    assert Speech.objects.count() == 2


def test_what_a_source_withdraws(written):
    _, failures = apply(written, withdrawn=["ballot", "report", "red", "sitting"])
    assert not Ballot.objects.current().filter(code="b1").exists()
    assert not Speech.objects.exists()
    # The history still needs them.
    assert failures.keys() == {"red", "sitting"} and Group.objects.count() == 2
    unused = GroupFact(**IN_CHAMBER, legislature="1", code="x", name="X")
    extra, _ = apply({}, created={"g": unused})
    apply(extra, withdrawn=["g"])
    assert not Group.objects.filter(code="x").exists()


def test_the_latest_name_of_a_person_is_kept(written):
    renamed = ballot(code="b6", votes=(CastVote(ADA._replace(name="Ada B."), "for", "red"),))
    apply({}, created={"b": renamed})
    assert Participant.objects.get(code="0").name == "Ada B."


def test_a_source_can_name_people_apart_from_their_votes(written):
    anonymous = Person("council", "9")
    vote = ballot(code="b9", votes=(CastVote(anonymous, "for", "red"),))
    apply({}, created={"b": vote})
    assert Participant.objects.get(code="9").name == "9"
    fact = PersonFact(scheme="council", code="9", name="Ines")
    targets, _ = apply({}, created={"p": fact, "b2": replace(vote, code="b10")})
    assert Participant.objects.get(code="9").name == "Ines"
    _, failures = apply(targets, withdrawn=["p"])
    assert "refer to it" in failures["p"]  # Votes still do.


def test_a_corrected_declaration_replaces_its_interests(written):
    former = facts()["declaration"]
    of_ada = Interest.objects.filter(declaration__participant__name="Ada")
    assert [str(one) for one in of_ada] == ["Demo Water Ltd", "Demo Bank"]
    apply(written, updated={"declaration": replace(former, interests=former.interests[1:])})
    assert of_ada.get().kind == "shareholding"
    apply(written, withdrawn=["declaration"])
    assert not Declaration.objects.filter(participant__name="Ada").exists()
    assert not of_ada.all().exists()


def test_history_cannot_lose_what_it_refers_to(written):
    with pytest.raises(django_models.ProtectedError):
        Text.objects.get(code="t1").delete()


def test_the_same_ballot_is_not_recorded_twice(written):
    _, failures = apply({}, created={"again": ballot()})
    assert "already recorded" in failures["again"]
    assert Ballot.objects.get(code="b1").valid.start.earliest == date(2020, 3, 10)


def test_the_steps_of_a_text_are_replaced(written):
    text = Text.objects.get(code="t2")
    assert list(text.steps.values_list("title", flat=True)) == ["Introduced", "Report"]
    rejected = replace(
        facts()["bill"], status="rejected", steps=(Step(date(2020, 4, 1), "Rejected", "rejected"),)
    )
    again, failures = apply(written, updated={"bill": rejected})
    assert not failures and again["bill"] == written["bill"]
    assert list(text.steps.values_list("kind", flat=True)) == ["rejected"]


def test_a_chamber_can_vote_on_the_text_of_another_one(written):
    Chamber.objects.create(code="other", name="Other")
    text = TextFact(chamber="other", code="t1", title="Their text")
    vote = ballot(code="b6", text="t1", text_chamber="other")
    _, failures = apply({}, created={"vote": vote, "text": text})
    assert not failures
    assert Ballot.objects.get(code="b6").text.title == "Their text"


def test_another_source_says_when_a_law_applies(written):
    Source.objects.create(code="journal", name="Official journal")
    chamber = Chamber.objects.get().code
    first = Step(date(2020, 5, 1), "Applies", "in_force")
    fact = StepsFact(chamber=chamber, law_number="2020-9", steps=(first,))
    journal = ParliamentLoader("journal")
    _, failures = journal.apply(changes(created={"steps": fact}), {})
    assert "2020-9" in failures["steps"]

    law = replace(facts()["bill"], law_number="2020-9")
    apply(written, updated={"bill": law})
    targets, failures = journal.apply(changes(created={"steps": fact}), {})
    assert not failures
    # Each source only replaces its own steps.
    apply(written, updated={"bill": law})
    text = Text.objects.get(law_number="2020-9")
    assert list(text.steps.values_list("title", flat=True))[-1] == "Applies"
    assert text.steps.count() == len(law.steps) + 1
    journal.apply(changes(withdrawn=["steps"]), targets)
    assert text.steps.count() == len(law.steps)
