"""How an indicator is shown: the classes of its colours, and its page in the admin."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse
from django_temporal_core import TemporalRange
from samples.data import load_factory, load_population

from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Observation, Scale
from django_indicators.scales import compute_limits, read_limits, write_limits


def limits(values, method, classes):
    return write_limits(compute_limits([Decimal(value) for value in values], method, classes))


@pytest.mark.parametrize(
    "values, method, classes, expected",
    [
        ("52.31 58.94 64.87 70.12 74.55 83.21".split(), "quantiles", 3, "65 75"),
        (range(0, 101), "equal", 4, "25 50 75"),
        ((1, 1_000_000), "growing", 3, "100 10000"),
        # More digits than usual are kept when two limits would be the same.
        ((1000, 1001, 1002, 1003), "quantiles", 4, "1001 1002 1003"),
        (("-2.5", "0", "2.5"), "equal", 2, "0"),
        # A class under the lowest figure would be empty.
        ((5, 5, 5, 9), "quantiles", 4, "9"),
        ((5, 5), "quantiles", 4, ""),
        ((), "quantiles", 4, ""),
        ((-4, 0), "growing", 4, ""),
    ],
)
def test_the_limits_are_few_and_easy_to_read(values, method, classes, expected):
    assert limits(values, method, classes) == expected


@pytest.mark.parametrize("text", ["2 1", "1 1", "1,5", "NaN", "Infinity"])
def test_unreadable_limits_are_refused(text):
    with pytest.raises((ArithmeticError, ValueError)):
        read_limits(text)


def population_display(**options):
    indicator = IndicatorDefinition.objects.get(code="population")
    unit = indicator.series.first().unit
    return IndicatorDisplay.objects.create(indicator=indicator, unit=unit, **options)


@pytest.mark.django_db
def test_the_limits_follow_the_figures():
    insee, _ = load_population()
    load_factory()
    display = population_display(classes=2)
    assert not display.is_published
    before = display.limits
    assert before == "65000000"
    display.refresh_limits()
    assert display.limits == before
    for year in range(2000, 2003):
        Observation.objects.create(series=insee, valid=TemporalRange.whole_year(year), value=5)
    display.refresh_limits()
    assert IndicatorDisplay.objects.get().limits == "54000000"


@pytest.mark.django_db
def test_typed_limits_stay():
    load_population()
    display = population_display(scale=Scale.MANUAL, limits=" 1000  2000.5 ")
    display.full_clean()
    display.refresh_limits()
    assert display.limits == "1000 2000.5"
    for wrong in ("", "2 1", "a lot", "1 2 3 4 5 6 7 8 9"):
        display.limits = wrong
        with pytest.raises(ValidationError, match="increasing numbers"):
            display.full_clean()


@pytest.mark.django_db
def test_it_is_published_on_the_page_of_the_indicator(client):
    client.force_login(get_user_model().objects.create_superuser("root"))
    load_population()
    indicator = IndicatorDefinition.objects.get(code="population")
    page = reverse("admin:django_indicators_indicatordefinition_change", args=[indicator.pk])
    assert client.get(page).status_code == 200
    data = {
        "name": "Population",
        "display-TOTAL_FORMS": 1,
        "display-INITIAL_FORMS": 0,
        "display-0-indicator": indicator.pk,
        "display-0-is_published": "on",
        "display-0-position": 3,
        "display-0-unit": indicator.series.first().unit_id,
        "display-0-scale": "quantiles",
        "display-0-classes": 6,
        "display-0-color": "green",
    }
    assert "Write a colour like" in client.post(page, data).text
    assert client.post(page, data | {"display-0-color": "#2E9E5B"}).status_code == 302
    display = IndicatorDisplay.objects.get()
    assert display.is_published and display.limits
    listed = client.get(reverse("admin:django_indicators_indicatordefinition_changelist"))
    assert listed.status_code == 200
