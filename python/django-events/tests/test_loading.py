from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django_temporal_core import TemporalRange
from django_temporal_core.models import Source

from django_events.loading import EventFact, EventLoader, PlaceFact, PlaceLoader
from django_events.models import Category, Event, Place

pytestmark = pytest.mark.django_db
LONDON = ("wikidata", "Q84")


@pytest.fixture(autouse=True)
def vocabulary():
    Category.objects.create(code="epidemic", name="Epidemic")
    Source.objects.create(code="archive", name="Archive", publisher="University")


def fact(title="Plague", **changes):
    values = {
        "category": "epidemic", "title": title, "valid": TemporalRange.whole_year(1665),
        "location": "London", "places": (LONDON,), "published_on": date(2021, 3, 21),
    }  # fmt: skip
    return EventFact(**values | changes)


def run(loader, targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return loader.apply(SimpleNamespace(**empty | changes), targets or {})


def load(targets=None, **changes):
    return run(EventLoader("archive"), targets, **changes)


def titles():
    return sorted(Event.objects.current().values_list("title", flat=True))


def test_events_are_created_revised_and_withdrawn():
    targets, failures = load(created={"a": fact(), "b": fact("Flu", places=())})
    assert not failures
    first = Event.objects.get(pk=targets["a"])
    assert first.places == [{"scheme": "wikidata", "code": "Q84"}]
    assert (first.deaths, first.published_on) == (None, date(2021, 3, 21))
    assert Place.objects.get().name == ""

    revised, failures = load(targets, updated={"a": fact(deaths=75000)}, withdrawn=["b"])
    assert not failures and titles() == ["Plague"]
    second = Event.objects.get(pk=revised["a"])
    assert (second.record_id, second.deaths) == (first.record_id, 75000)


def test_an_event_that_cannot_be_recorded_does_not_stop_the_others():
    targets, _ = load(created={"a": fact()})
    wrong = fact("Wrong", category="party")
    _, failures = load(targets, created={"b": wrong, "c": fact("Flu")}, updated={"a": wrong})
    assert set(failures) == {"a", "b"} and "party" in failures["a"]
    # The former version stays until something can replace it.
    assert titles() == ["Flu", "Plague"]


def test_an_event_can_belong_to_a_wider_one():
    targets, _ = load(created={"a": fact("Siege", code="Q2", part_of=("Q1",))})
    siege = Event.objects.get(pk=targets["a"])
    assert (siege.code, siege.part_of) == ("Q2", ["Q1"])
    siege.full_clean()
    siege.part_of = "Q1"
    with pytest.raises(ValidationError, match="list of codes"):
        siege.full_clean()


def test_a_correction_by_hand_is_never_overwritten():
    targets, _ = load(created={"a": fact(), "b": fact("Flu")})
    for event in Event.objects.all():
        event.correct(note="Checked")
    _, failures = load(targets, updated={"a": fact("Other")}, withdrawn=["b"])
    assert set(failures) == {"a", "b"}
    assert titles() == ["Flu", "Plague"]


def test_a_place_receives_its_name_and_its_point():
    load(created={"a": fact()})
    london = PlaceFact(
        scheme="wikidata", code="Q84", name="London",
        latitude=Decimal("51.5"), longitude=Decimal("-0.1"), area_km2=Decimal(1572),
    )  # fmt: skip
    lost = PlaceFact(
        scheme="wikidata", code="Q1", name="Lost", latitude=Decimal(95), longitude=Decimal(0)
    )
    written, failures = run(PlaceLoader(), created={"Q84": london, "Q1": lost})
    assert (written, set(failures)) == ({"Q84": "wikidata/Q84"}, {"Q1"})
    assert Place.objects.get().name == "London"
