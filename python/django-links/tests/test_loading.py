from datetime import date
from types import SimpleNamespace

import pytest
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_links.loading import End, LinkFact, LinkLoader
from django_links.models import Kind, Link, Party

pytestmark = pytest.mark.django_db
NORTH, SOUTH = End("country", "n", "Nord"), End("country", "s", "Sud")


@pytest.fixture(autouse=True)
def vocabulary():
    Kind.objects.create(code="exports", name="Sells to", reverse_name="Buys from", unit="USD")
    Kind.objects.create(code="ally", name="Ally of", reverse_name="Ally of")
    Source.objects.create(code="customs", name="Customs", publisher="State")


def fact(value=100, **changes):
    values = {
        "kind": "exports", "origin": NORTH, "destination": SOUTH, "value": value,
        "valid": TemporalRange.whole_year(2020), "published_on": date(2021, 3, 21),
    }  # fmt: skip
    return LinkFact(**values | changes)


def load(targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return LinkLoader("customs").apply(SimpleNamespace(**empty | changes), targets or {})


def values():
    return sorted(Link.objects.current().values_list("value", flat=True))


def test_links_are_created_revised_and_withdrawn():
    back = fact(50, origin=SOUTH, destination=NORTH)
    targets, failures = load(created={"a": fact(), "b": back})
    assert not failures and values() == [50, 100]
    assert set(Party.objects.values_list("label", flat=True)) == {"Nord", "Sud"}
    first = Link.objects.get(pk=targets["a"])
    assert first.published_on == date(2021, 3, 21)

    revised, failures = load(targets, updated={"a": fact(120)}, withdrawn=["b"])
    assert not failures and values() == [120]
    assert Link.objects.get(pk=revised["a"]).record_id == first.record_id


def test_a_link_that_cannot_be_recorded_does_not_stop_the_others():
    ally = {"kind": "ally", "valid": TemporalRange(date(1949, 4, 4), PartialDate.open())}
    targets, failures = load(
        created={
            "good": fact(None, **ally),
            "value": fact(5, **ally),
            "none": fact(None),
            "party": fact(kind="party"),
            "float": fact(1.5),
            "self": fact(destination=NORTH),
            "first": fact(7),
            "twin": fact(8),
        }
    )
    # The twins are for the same period: only one can be recorded.
    assert set(failures) == {"value", "none", "party", "float", "self", "twin"}
    assert set(targets) == {"good", "first"}
    assert "USD" in failures["none"] and "party" in failures["party"]


def test_the_former_version_stays_when_the_new_one_fails():
    targets, _ = load(created={"a": fact()})
    written, failures = load(targets, updated={"a": fact(destination=NORTH)})
    assert set(failures) == {"a"} and values() == [100]
    assert written["a"] == str(Link.objects.current().get().pk)


def test_a_correction_by_hand_is_never_overwritten():
    targets, _ = load(created={"a": fact(), "b": fact(5, valid=TemporalRange.whole_year(2021))})
    for link in Link.objects.all():
        link.correct(title="Checked")
    _, failures = load(targets, updated={"a": fact(1)}, withdrawn=["b"])
    assert set(failures) == {"a", "b"} and values() == [5, 100]
