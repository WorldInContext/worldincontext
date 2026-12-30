"""The United Nations fill what the other sources lack, and what is left is listed."""

import gzip
from datetime import date

from data_bridge import Rejection
from django.core.management import call_command
from django_data_coverage.models import CoverageGap, CoverageRecord, Dataset
from django_geography_core.models import Perspective

from worldincontext.providers.united_nations import UnitedNationsPopulationProvider
from worldincontext.society.population.pipelines import find_country


def test_the_united_nations_give_estimates_then_projections(tmp_path):
    path = tmp_path / "un.csv.gz"
    rows = [
        "ISO3_code,Location,Notes,Time,TPopulation1July",
        ",World,,1950,2493092.848",
        "TWN,Taiwan,8,2023,23317.145",
        "FRA,France,26,2024,66548.53",
        "FRA,France,26,2025,?",
        "FRA,France,26,2026,66746.401",
    ]
    with gzip.open(path, "wt", encoding="utf-8-sig") as file:
        file.write("\n".join(rows))
    taiwan, france, unreadable = UnitedNationsPopulationProvider().read(path)
    assert (taiwan.key, str(taiwan.value), taiwan.status) == ("TWN/2023", "23317145", "estimated")
    assert (str(france.value), france.status) == ("66548530", "forecast")
    assert "France métropolitaine" in france.population
    assert isinstance(unreadable, Rejection)


def test_what_is_missing_is_listed_until_a_source_has_it(world_loaded):
    call_command("demo")
    Perspective.objects.update(key="reference")
    assert find_country("XKX") == []

    def listed():
        call_command("run_pipeline", "missing-data")
        rows = CoverageGap.objects.order_by("label", "valid_from")
        return list(rows.values_list("label", "valid_from", "valid_to"))

    # The first figure of all is from 1980.
    west = ("Allemagne de l'Ouest", date(1980, 1, 1), date(1990, 10, 3))
    before = listed()
    assert west in before
    assert ("France", date(1981, 1, 1), date(2020, 1, 1)) in before
    assert ("France", date(2021, 1, 1), None) in before

    key = CoverageGap.objects.get(label=west[0]).subject_key
    Dataset.objects.create(code="new", name="New").replace_coverage(
        [
            CoverageRecord(
                domain="population",
                subject_kind="territory",
                subject_key=key,
                granularity="country",
                stage="published",
            )
        ]
    )
    assert set(before) - set(listed()) == {west}
