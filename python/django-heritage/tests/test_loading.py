from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_heritage.loading import SiteFact, SiteLoader
from django_heritage.models import Kind, Site, Start

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def vocabulary():
    Kind.objects.create(code="monument", name="Monuments")
    Source.objects.create(code="inventory", name="Inventory", publisher="State")


def fact(name="Castle", **changes):
    values = {
        "kind": "monument",
        "name": name,
        "starts_when": Start.BUILT,
        "valid": TemporalRange(PartialDate.century(12), PartialDate.open()),
        "protections": (("Listed", "1862"),),
    }
    return SiteFact(**values | changes)


def load(targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return SiteLoader("inventory").apply(SimpleNamespace(**empty | changes), targets or {})


def names():
    return sorted(Site.objects.current().values_list("name", flat=True))


def test_sites_are_created_revised_and_withdrawn():
    targets, failures = load(created={"a": fact(), "b": fact("Mill")})
    assert not failures
    first = Site.objects.get(pk=targets["a"])
    first.full_clean()
    assert first.protections == [{"name": "Listed", "since": "1862"}]

    revised, failures = load(targets, updated={"a": fact("Old castle")}, withdrawn=["b"])
    assert not failures and names() == ["Old castle"]
    assert Site.objects.get(pk=revised["a"]).record_id == first.record_id


def test_a_site_that_cannot_be_recorded_does_not_stop_the_others():
    targets, _ = load(created={"a": fact()})
    wrong = fact("Wrong", kind="party")
    nowhere = fact("Nowhere", latitude=Decimal(95), longitude=Decimal(0))
    _, failures = load(
        targets, created={"b": nowhere, "c": fact("Mill")}, updated={"a": wrong}
    )  # fmt: skip
    assert set(failures) == {"a", "b"} and "party" in failures["a"]
    # The former version stays until something can replace it.
    assert names() == ["Castle", "Mill"]


def test_a_correction_by_hand_is_never_overwritten():
    targets, _ = load(created={"a": fact(), "b": fact("Mill")})
    for site in Site.objects.all():
        site.correct(nature="Checked")
    _, failures = load(targets, updated={"a": fact("Other")}, withdrawn=["b"])
    assert set(failures) == {"a", "b"}
    assert names() == ["Castle", "Mill"]


def test_protections_have_a_form():
    targets, _ = load(created={"a": fact()})
    site = Site.objects.get(pk=targets["a"])
    site.protections = [{"name": "Listed"}]
    with pytest.raises(ValidationError, match="protections"):
        site.full_clean()
