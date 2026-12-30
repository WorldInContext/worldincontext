from datetime import date
from types import SimpleNamespace

import pytest
from pricing.models import Product, Sales

from django_temporal_core import TemporalRange
from django_temporal_core import loading as module
from django_temporal_core.loading import REVISED, VersionLoader

pytestmark = pytest.mark.django_db
FIRST_DAY = date(2021, 3, 1)


class SalesLoader(VersionLoader):
    """A fact is a year and a number of units."""

    model = Sales

    def prepare(self, facts):
        self.product, _ = Product.objects.get_or_create(name=self.source)

    def version(self, fact):
        year, units = fact
        if units is None:
            raise ValueError("No units.")
        return Sales(
            product=self.product,
            units=units,
            valid=TemporalRange.whole_year(year),
            published_on=FIRST_DAY,
        )


def load(targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return SalesLoader("bread").apply(SimpleNamespace(**empty | changes), targets or {})


def current():
    return dict(Sales.objects.current().values_list("valid_from_earliest__year", "units"))


def test_facts_are_created_revised_and_withdrawn():
    targets, failures = load(created={"a": (2020, 1), "b": (2021, 2)})
    assert not failures and current() == {2020: 1, 2021: 2}

    revised, failures = load(targets, updated={"a": (2020, 3)}, withdrawn=["b"])
    assert not failures and current() == {2020: 3}
    assert set(revised) == {"a"}
    records = [Sales.objects.get(pk=pk["a"]).record_id for pk in (targets, revised)]
    assert records[0] == records[1]


@pytest.mark.parametrize("batch", [2, 500])
def test_a_bad_fact_does_not_stop_the_others(monkeypatch, batch):
    monkeypatch.setattr(module, "BATCH", batch)
    good = {f"g{year}": (year, 1) for year in range(2001, 2008)}
    # The twin is for the same period as another one, which only the database sees.
    written, failures = load(created={"none": (2000, None), **good, "twin": (2003, 9)})
    assert set(written) == set(good) and set(failures) == {"none", "twin"}
    assert failures["none"] == "No units."
    assert current() == dict(good.values())
    assert {Sales.objects.get(pk=pk).valid.start.earliest.year for pk in written.values()} == set(
        current()
    )


@pytest.mark.parametrize("wrong", [(2020, None), (2021, 5)])
def test_the_former_version_stays_when_the_new_one_fails(wrong):
    targets, _ = load(created={"a": (2020, 1), "b": (2021, 2)})
    written, failures = load(targets, updated={"a": wrong})
    assert set(failures) == {"a"} and current() == {2020: 1, 2021: 2}
    restored = Sales.objects.current().get(pk=written["a"])
    assert restored.published_on == FIRST_DAY
    assert restored.record_id == Sales.objects.get(pk=targets["a"]).record_id


def test_a_version_revised_by_hand_is_left_as_it_is():
    targets, _ = load(created={"a": (2020, 1), "b": (2021, 2)})
    for sales in Sales.objects.all():
        sales.correct(units=7)
    written, failures = load(targets, updated={"a": (2020, 3)}, withdrawn=["b"])
    assert not written and failures == {"a": REVISED, "b": REVISED}
    assert current() == {2020: 7, 2021: 7}
