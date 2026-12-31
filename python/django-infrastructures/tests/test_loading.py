from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_infrastructures.loading import InfrastructureFact, InfrastructureLoader
from django_infrastructures.models import Category, Infrastructure, Kind

pytestmark = pytest.mark.django_db
POINT = {"type": "Point", "coordinates": [2.5, 48.5]}
LINE = {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}


@pytest.fixture(autouse=True)
def vocabulary():
    plants = Kind.objects.create(code="plants", name="Plants", is_line=False, unit="MW")
    roads = Kind.objects.create(code="roads", name="Roads", is_line=True)
    Category.objects.create(kind=plants, code="wind", name="Wind")
    Category.objects.create(kind=roads, code="major", name="Major")
    Source.objects.create(code="atlas", name="Atlas", publisher="State")


def fact(size=100, **changes):
    values = {
        "kind": "plants", "category": "wind", "shape": POINT, "name": "Hill",
        "size": size and Decimal(size), "published_on": date(2021, 6, 1),
        "valid": TemporalRange(PartialDate.year(2010), PartialDate.open()),
    }  # fmt: skip
    return InfrastructureFact(**values | changes)


def load(targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return InfrastructureLoader("atlas").apply(SimpleNamespace(**empty | changes), targets or {})


def sizes():
    return sorted(Infrastructure.objects.current().values_list("size", flat=True))


def test_infrastructures_are_created_revised_and_withdrawn():
    targets, failures = load(created={"a": fact(), "b": fact(50)})
    assert not failures and sizes() == [50, 100]
    first = Infrastructure.objects.get(pk=targets["a"])
    assert (first.shape.coords, first.shape.srid) == ((2.5, 48.5), 4326)

    revised, failures = load(targets, updated={"a": fact(120)}, withdrawn=["b"])
    assert not failures and sizes() == [120]
    assert Infrastructure.objects.get(pk=revised["a"]).record_id == first.record_id


def test_one_that_cannot_be_recorded_does_not_stop_the_others():
    unknown = TemporalRange(PartialDate.unknown(), PartialDate.open())
    road = {"kind": "roads", "category": "major", "size": None}
    targets, failures = load(
        created={
            "good": fact(),
            "road": fact(shape=LINE, **road),
            "no size": fact(None),
            "category": fact(category="tidal"),
            "line": fact(shape=LINE),
            "point": fact(**road),
            "size of a road": fact(shape=LINE, **road | {"size": Decimal(5)}),
            "zero": fact(Decimal("0.0000")),
            "broken": fact(shape={"type": "Point"}),
            "never seen": fact(valid=unknown),
            "seen": fact(valid=unknown, seen_on=date(2021, 6, 1)),
        }
    )
    assert set(targets) == {"good", "road", "no size", "seen"}
    assert len(failures) == 7
    assert "no size" in failures["size of a road"] and "tidal" in failures["category"]


def test_the_former_version_stays_when_the_new_one_fails():
    targets, _ = load(created={"a": fact()})
    written, failures = load(targets, updated={"a": fact(category="tidal")})
    assert set(failures) == {"a"} and sizes() == [100]
    current = Infrastructure.objects.current().get()
    assert (written["a"], current.published_on) == (str(current.pk), date(2021, 6, 1))


def test_a_correction_by_hand_is_never_overwritten():
    targets, _ = load(created={"a": fact(), "b": fact(5)})
    for one in Infrastructure.objects.all():
        one.correct(name="Checked")
    _, failures = load(targets, updated={"a": fact(1)}, withdrawn=["b"])
    assert set(failures) == {"a", "b"} and sizes() == [5, 100]
