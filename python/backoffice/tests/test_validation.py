from decimal import Decimal

import pytest
from django.core.management import call_command
from django_data_coverage.models import SourceRule
from django_indicators.models import Observation, SeriesComparison
from django_temporal_core.models import Source


def compare(**which):
    call_command("run_pipeline", "source-comparison")
    return SeriesComparison.objects.get(**which)


@pytest.fixture
def france(db):
    call_command("demo")


def test_a_difference_of_scope_is_said_and_not_called_a_gap(france):
    row = compare()
    assert (row.reference.source.publisher, row.other.source.publisher) == ("Insee", "World Bank")
    assert row.outcome == "not_comparable"
    assert "not stated" in row.detail


def test_a_gap_is_kept_until_it_changes_and_never_touches_the_figures(france):
    insee = Source.objects.get(publisher="Insee").series.get()
    other = Source.objects.get(publisher="World Bank")
    twin = other.series.create(
        indicator=insee.indicator, subject=insee.subject, unit=insee.unit,
        population=insee.population,
    )  # fmt: skip
    former = insee.observations.current().earliest("valid_from_earliest")
    figure = Observation.objects.create(series=twin, valid=former.valid, value=60000000)
    row = compare(other=twin)
    assert (row.outcome, row.gaps, row.is_reviewed) == ("gap", 1, False)
    assert row.largest_gap == Decimal("0.116666")
    SeriesComparison.objects.filter(other=twin).update(is_reviewed=True, note="Seen")
    assert compare(other=twin).is_reviewed

    figure.correct(value=61000000)
    row = compare(other=twin)
    assert (row.is_reviewed, row.note) == (False, "Seen")
    assert insee.observations.current().earliest("valid_from_earliest").pk == former.pk

    # Once it no longer validates, there is nothing left to compare.
    SourceRule.objects.filter(support="validation").update(support="enrichment")
    call_command("run_pipeline", "source-comparison")
    assert not SeriesComparison.objects.exists()
