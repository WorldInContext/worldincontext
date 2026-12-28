from datetime import date

import pytest
from chronicle.data import load_events
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction

from django_events.models import Event, Place

pytestmark = pytest.mark.django_db


def test_an_event_dated_by_years_covers_them_all():
    load_events()

    def on(*day):
        return sorted(Event.objects.as_of(date(*day)).values_list("title", flat=True))

    assert on(1979, 1, 1) == ["Peste"]
    assert on(1980, 6, 1) == ["Grippe", "Peste", "Traité sans lieu"]
    assert on(1981, 12, 31) == ["Peste"]
    assert on(1982, 1, 1) == []


def test_a_correction_keeps_the_places():
    load_events()
    plague = Event.objects.get(title="Peste")
    assert plague.correct(deaths=13000).places == plague.places
    assert Event.objects.current().get(title="Peste").deaths == 13000


@pytest.mark.parametrize(
    "places",
    [
        "sample/1",
        [{"scheme": "sample"}],
        [{"scheme": "sample", "code": 1}],
        [{"scheme": "sample", "code": "1"}] * 2,
        [{"scheme": "sample", "code": "nowhere"}],
    ],
)
def test_places_must_be_known(places):
    load_events()
    event = Event.objects.first()
    event.places = places
    with pytest.raises(ValidationError, match="(?i)place"):
        event.clean()


def test_a_toll_is_known_or_bounded_but_not_both():
    load_events()
    flu = Event.objects.get(title="Grippe")
    with pytest.raises(IntegrityError), transaction.atomic():
        flu.correct(deaths=0)


def test_a_point_is_whole_and_on_earth():
    for wrong in ({"latitude": 1}, {"latitude": 91, "longitude": 0}, {"area_km2": 0}):
        with pytest.raises(IntegrityError), transaction.atomic():
            Place.objects.create(scheme="sample", code="1", **wrong)


def test_the_example_and_the_admin(admin_client, capsys):
    call_command("demo")
    call_command("demo")
    assert "Peste (Exempleville and Exampleland)" in capsys.readouterr().out
    assert Event.objects.count() == 3
    for model in ("event", "place", "category", "source"):
        page = admin_client.get(f"/admin/django_events/{model}/")
        assert page.status_code == 200
    assert "&lt; 10000" in admin_client.get("/admin/django_events/event/").text
