from collections import namedtuple
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse

from django_temporal_core.models import Place
from django_temporal_core.places import PlaceFact, PlaceLoader, PlaceRef, find_or_add

pytestmark = pytest.mark.django_db
Changes = namedtuple("Changes", "created updated withdrawn", defaults=({}, {}, []))
LONDON = PlaceFact(
    scheme="wikidata", code="Q84", name="London", level="city",
    latitude=Decimal("51.5"), longitude=Decimal("-0.1"), area_km2=Decimal(1572),
)  # fmt: skip


def test_a_point_is_whole_and_on_earth():
    for wrong in ({"latitude": 1}, {"latitude": 91, "longitude": 0}, {"area_km2": 0}):
        with pytest.raises(IntegrityError), transaction.atomic():
            Place.objects.create(scheme="sample", code="1", **wrong)


def test_a_place_is_added_once_then_receives_its_name_and_its_point():
    wanted = [PlaceRef(scheme="wikidata", code="Q84"), PlaceRef(scheme="town", code="1", level="t")]
    found = find_or_add([*wanted, wanted[0]])
    assert find_or_add(wanted) == found
    assert found.keys() == {("wikidata", "Q84"), ("town", "1")}
    lost = PlaceFact(
        scheme="wikidata", code="Q1", name="Lost", latitude=Decimal(95), longitude=Decimal(0)
    )
    paris = PlaceFact(scheme="wikidata", code="Q90", name="Paris")
    facts = {"Q84": LONDON, "Q1": lost, "Q90": paris}
    written, failures = PlaceLoader().apply(Changes(facts), {})
    assert written == {"Q84": "wikidata/Q84", "Q90": "wikidata/Q90"}
    assert failures.keys() == {"Q1"}
    london = Place.objects.get(code="Q84")
    assert (london.pk, london.name) == (found["wikidata", "Q84"], "London")
    assert (london.level, london.area_km2) == ("city", 1572)
    # Facts still refer to a place that has left the register.
    assert PlaceLoader().apply(Changes(withdrawn=["Q84"]), written) == ({}, {})
    assert Place.objects.count() == 3


def test_a_place_is_never_deleted_by_hand(client):
    PlaceLoader().apply(Changes({"Q84": LONDON}), {})
    client.force_login(get_user_model().objects.create_superuser("chief", password="x"))
    assert "London" in client.get(reverse("admin:django_temporal_core_place_changelist")).text
    page = [Place.objects.get().pk]
    assert (
        client.get(reverse("admin:django_temporal_core_place_change", args=page)).status_code == 200
    )
    assert (
        client.get(reverse("admin:django_temporal_core_place_delete", args=page)).status_code == 403
    )
