from datetime import date
from types import SimpleNamespace

import pytest
from django_temporal_core.models import Source

from django_elections.loading import (
    AffiliationRef,
    ChoiceFact,
    ElectionFact,
    ElectionLoader,
    ResultFact,
)
from django_elections.models import Affiliation, Election, Result

pytestmark = pytest.mark.django_db
DAY = date(2020, 4, 5)
PARTY = AffiliationRef(scheme="sample", code="BLU", name="Blue", color="#1F6FB2")


@pytest.fixture(autouse=True)
def source():
    return Source.objects.create(code="ministry", name="Results", publisher="Ministry")


def election(code="e", **changes):
    choices = (ChoiceFact(code="1", name="One", affiliation=PARTY), ChoiceFact(code="2", name="2"))
    values = {"code": code, "kind": "president", "name": "Election", "held_on": DAY}
    return ElectionFact(**values | {"choices": choices} | changes)


def result(place="north", votes=None, **changes):
    values = {
        "election": "e", "place_kind": "place", "place_key": place, "label": place,
        "votes": votes or {"1": 5, "2": 7}, "registered": 20, "voters": 15, "expressed": 12,
        "published_on": date(2020, 4, 8),
    }  # fmt: skip
    return ResultFact(**values | changes)


def load(targets=None, source="ministry", **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    changes = SimpleNamespace(**empty | changes)
    return ElectionLoader(source).apply(changes, targets or {})


def current():
    return {one.place_key: one for one in Result.objects.current()}


def test_results_are_created_revised_and_withdrawn():
    # The results can come before their election.
    targets, failures = load(
        created={"n": result(), "s": result("south", {"1": 1}), "e": election()}
    )
    assert not failures
    first = current()["north"]
    assert first.votes == [{"choice": "2", "votes": 7}, {"choice": "1", "votes": 5}]
    assert (first.valid_from_earliest, first.valid_to_latest) == (DAY, date(2020, 4, 6))
    assert (first.blank, first.spoiled) == (None, None)

    revised, failures = load(
        targets, updated={"n": result(votes={"1": 6, "2": 6})}, withdrawn=["s"]
    )
    assert not failures
    (found,) = current().values()
    assert found.record_id == first.record_id
    # A tie is always written in the same way.
    assert [item["choice"] for item in found.votes] == ["1", "2"]
    assert revised["n"] == f"result/{found.pk}"


def test_a_result_that_cannot_be_recorded_does_not_stop_the_others():
    wrong = {
        "choice": result("a", {"9": 1}),
        "votes": result("b", {"1": -1}),
        "voters": result("c", voters=21),
        "election": result("d", election="unknown"),
        "twice": result(),
    }
    targets, failures = load(created={"e": election(), "good": result(), **wrong})
    assert failures.keys() == wrong.keys()
    assert "Unknown choice: 9" in failures["choice"]
    assert targets.keys() == {"e", "good"}

    # A revision that fails leaves the former version.
    for bad in ("choice", "voters"):
        change = result(votes=wrong[bad].votes, voters=wrong[bad].voters)
        targets, failures = load(targets, updated={"good": change})
        assert failures.keys() == targets.keys() == {"good"}
        assert current()["north"].voters == 15
        assert current()["north"].published_on == date(2020, 4, 8)


def test_a_correction_made_by_hand_is_kept():
    targets, _ = load(created={"e": election(), "n": result()})
    Result.objects.get().correct(voters=16)
    _, failures = load(targets, updated={"n": result(voters=17)})
    assert "by hand" in failures["n"]
    assert current()["north"].voters == 16


def test_an_election_is_updated_but_not_moved_nor_taken_from_another_source():
    targets, _ = load(created={"e": election(), "n": result()})
    Affiliation.objects.update(name="Renamed", color="#000000")
    _, failures = load(targets, updated={"e": election(name="Better name")})
    assert not failures
    assert Election.objects.get().name == "Better name"
    # An administrator chose this name and this colour.
    assert str(Affiliation.objects.get()) == "Renamed"

    _, failures = load(targets, updated={"e": election(held_on=date(2020, 4, 6))})
    assert "cannot change" in failures["e"]
    Source.objects.create(code="other", name="Other", publisher="Other")
    _, failures = load(source="other", created={"e": election(), "n": result("south")})
    assert "Another source" in failures["e"]
    assert "Unknown election" in failures["n"]
    # Withdrawn, it stays without results.
    load(targets, withdrawn=["e", "n"])
    assert Election.objects.count() == 1
    assert not current()
