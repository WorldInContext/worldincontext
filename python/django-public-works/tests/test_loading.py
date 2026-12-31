from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django_temporal_core import TemporalRange
from django_temporal_core.models import Place, Source
from django_temporal_core.places import PlaceFact, PlaceLoader, PlaceRef

from django_public_works.amounts import Amount
from django_public_works.contractors import Contractor
from django_public_works.loading import AwardedWorkFact, WorkFact, WorkLoader
from django_public_works.models import AmountKind, Work

pytestmark = pytest.mark.django_db
TOWN = PlaceRef(scheme="insee-commune", code="25318", level="municipality")


@pytest.fixture(autouse=True)
def vocabulary():
    AmountKind.objects.create(code="planned_cost", name="Planned cost", is_cost=True)
    Source.objects.create(code="grants", name="Grants", publisher="State")


def cost(value, **changes):
    values = {"kind": "planned_cost", "value": Decimal(value), "currency": "EUR"}
    return Amount(**values | changes)


def fact(title="Giratoire", **changes):
    values = {
        "title": title, "valid": TemporalRange.whole_year(2025), "place": TOWN,
        "amounts": (cost("271336.00"),), "published_on": date(2026, 7, 24),
    }  # fmt: skip
    return WorkFact(**values | changes)


def run(loader, targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return loader.apply(SimpleNamespace(**empty | changes), targets or {})


def load(targets=None, **changes):
    return run(WorkLoader("grants"), targets, **changes)


def titles():
    return sorted(Work.objects.current().values_list("title", flat=True))


def test_works_are_created_revised_and_withdrawn():
    targets, failures = load(created={"a": fact(), "b": fact("École", place=None)})
    assert not failures
    first = Work.objects.get(pk=targets["a"])
    assert (first.place.code, first.place.latitude) == ("25318", None)
    assert first.amounts == [
        {"kind": "planned_cost", "value": "271336.00", "currency": "EUR", "with_tax": None}
    ]
    assert first.published_on == date(2026, 7, 24)

    revised, _ = load(targets, updated={"a": fact("Rond-point")}, withdrawn=["b"])
    assert titles() == ["Rond-point"]
    assert Work.objects.get(pk=revised["a"]).record_id == first.record_id
    assert Place.objects.count() == 1


def test_works_that_cannot_be_recorded_do_not_stop_the_others():
    wrong = {
        "kind": fact(amounts=(cost(1, kind="bribe"),)),
        "size": fact(amounts=(cost("1e30"),)),
        "title": fact(""),
        "owner": fact(owner_scheme="siren"),
    }
    targets, failures = load(created={"good": fact(), **wrong})
    assert targets.keys() == {"good"}
    assert failures.keys() == wrong.keys()
    assert "Unknown kind of amount: bribe" in failures["kind"]

    # A revision that fails leaves the former version.
    for bad in ("kind", "title"):
        targets, failures = load(targets, updated={"good": wrong[bad]})
        assert failures.keys() == targets.keys() == {"good"}
        (kept,) = Work.objects.current()
        assert (kept.title, kept.published_on) == ("Giratoire", date(2026, 7, 24))


def test_a_correction_made_by_hand_is_kept():
    targets, _ = load(created={"a": fact()})
    Work.objects.get().correct(title="By hand")
    _, failures = load(targets, updated={"a": fact("New")})
    assert "by hand" in failures["a"]
    assert titles() == ["By hand"]


def test_places_are_filled_before_or_after_the_works():
    load(created={"a": fact()})
    facts = {
        code: PlaceFact(
            scheme="insee-commune", code=code, level="municipality", name=name,
            latitude=Decimal(latitude), longitude=Decimal("6.4"), citation="IGN",
        )
        for code, name, latitude in (("25318", "Jougne", "46.76"), ("1", "Nowhere", "95"))
    }  # fmt: skip
    targets, failures = run(PlaceLoader(), created=facts)
    assert targets == {"25318": "insee-commune/25318"}
    assert failures.keys() == {"1"}
    town = Work.objects.get().place
    assert (town.name, town.latitude) == ("Jougne", Decimal("46.76"))

    # Works still refer to a place that has left the register.
    run(PlaceLoader(), targets, withdrawn=["25318"])
    assert Place.objects.get().name == "Jougne"


def test_the_companies_chosen_for_the_works_are_kept_from_one_version_to_the_next():
    def awarded(*contractors):
        return AwardedWorkFact(**vars(fact()) | {"contractors": contractors})

    company = Contractor(name="Routes", scheme="siren", code="1")
    targets, failures = load(
        created={
            "a": awarded(company, Contractor(name="Unknown")),
            "unnamed": awarded(Contractor(name=" ")),
            "code": awarded(Contractor(name="Routes", code="1")),
        }
    )
    assert failures.keys() == {"unnamed", "code"}
    work = Work.objects.get()
    assert work.contractors[0] == {"name": "Routes", "scheme": "siren", "code": "1"}
    work.correct(title="By hand")
    assert Work.objects.current().get().contractors == work.contractors
