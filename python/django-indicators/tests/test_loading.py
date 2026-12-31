from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django_temporal_core import TemporalRange
from django_temporal_core.models import Source

from django_indicators.loading import ObservationFact, ObservationLoader
from django_indicators.models import IndicatorDefinition, Observation, Series, Unit

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def vocabulary():
    IndicatorDefinition.objects.create(code="output", name="Output")
    Unit.objects.create(code="part", name="Parts")
    Source.objects.create(code="log", name="Log", publisher="Factory")


def fact(value, year=2020, **changes):
    values = {
        "indicator": "output", "subject_kind": "machine", "subject_key": "press-3",
        "unit": "part", "valid": TemporalRange.whole_year(year), "label": "Press 3",
        "value": None if value is None else Decimal(value), "published_on": date(2021, 1, 5),
    }  # fmt: skip
    return ObservationFact(**values | changes)


def load(targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return ObservationLoader("log").apply(SimpleNamespace(**empty | changes), targets or {})


def current():
    return sorted(o.value for o in Observation.objects.current())


def test_figures_are_created_revised_and_withdrawn():
    targets, failures = load(created={"a": fact("1.50"), "b": fact(7, 2021)})
    assert not failures
    series = Series.objects.get()
    assert (series.subject.label, series.source.code) == ("Press 3", "log")
    first = Observation.objects.get(pk=targets["a"])
    assert (str(first.value), first.published_on) == ("1.50", date(2021, 1, 5))

    revised, _ = load(targets, updated={"a": fact(2)}, withdrawn=["b"])
    assert current() == [2]
    assert Series.objects.count() == 1
    assert Observation.objects.get(pk=revised["a"]).record_id == first.record_id


def test_a_figure_that_cannot_be_recorded_does_not_stop_the_others():
    wrong = {
        "unit": fact(1, unit="ton"),
        "status": fact(None),
        "twice": fact(3),
        "size": fact("1e30", 2022),
        "dimension": fact(1, dimensions=(("shift", "day"),)),
    }
    targets, failures = load(created={"good": fact(1), **wrong})
    assert targets.keys() == {"good"}
    assert failures.keys() == wrong.keys()
    assert "Unknown indicator or unit: ton" in failures["unit"]
    assert current() == [1]

    # A revision that fails leaves the former figure.
    targets, failures = load(targets, updated={"good": fact(None)})
    assert failures.keys() == targets.keys() == {"good"}
    assert current() == [1]


def test_a_correction_made_by_hand_is_kept():
    targets, _ = load(created={"a": fact(1)})
    Observation.objects.get().correct(value=5)
    _, failures = load(targets, updated={"a": fact(2)})
    assert "by hand" in failures["a"]
    assert current() == [5]
