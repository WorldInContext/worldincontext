"""The SQL shared with other languages must return what the ORM recorded."""

import re
from datetime import date
from pathlib import Path

import pytest
from django.db import connection
from django.utils import timezone
from django_temporal_core.models import Source
from samples.data import load_factory, load_population

from django_indicators import SCHEMA_CONTRACT_VERSION
from django_indicators.models import Observation

CONTRACT = Path(__file__).parents[3] / "contracts" / "indicators" / f"v{SCHEMA_CONTRACT_VERSION}"
pytestmark = pytest.mark.django_db(transaction=True)


def query(*parameters):
    *parameters, known_at = parameters
    parameters.append(known_at and connection.ops.adapt_datetimefield_value(known_at))
    sql = re.sub(r"\$(\d)", r"%(p\1)s", (CONTRACT / "observations.sql").read_text())
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(parameters, 1)})
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def test_population_with_its_source():
    load_population()
    insee, world_bank = query("population", "territory", "FRA", date(1980, 1, 1), None)
    assert (insee["value"], insee["status"], insee["unit"]) == (53731387, "reported", "person")
    assert insee["source_url"] == "https://www.insee.fr/fr/statistiques/7746154"
    assert insee["certainly_valid"] and insee["published_on"] == date(2024, 1, 16)
    assert (world_bank["value"], world_bank["source_publisher"]) == (55274184, "World Bank")
    # Insee gives a figure for 1 January, the World Bank for the year.
    (mid_year,) = query("population", "territory", "FRA", date(1980, 6, 1), None)
    assert mid_year["source"] == "world-bank-sp.pop.totl"


def test_absences_dimensions_and_past_knowledge():
    load_factory()
    parameters = ("defects", "machine", "press-3", date(2026, 3, 2))
    before = timezone.now()
    Observation.objects.get(status="not_collected").correct(value=4, status="estimated")

    def figures(known_at):
        rows = query(*parameters, known_at)
        assert {(row["method"], row["method_version"]) for row in rows} == {
            ("visual-inspection", "2")
        }
        return [(row["value"], row["status"]) for row in rows]

    assert figures(None) == [(0, "reported"), (4, "estimated"), (None, "not_applicable")]
    assert figures(before) == [(0, "reported"), (None, "not_collected"), (None, "not_applicable")]


def test_a_source_that_is_not_published_is_never_read():
    load_population()
    question = ("population", "territory", "FRA", date(1980, 1, 1), None)
    assert query(*question)
    Source.objects.update(is_published=False)
    assert query(*question) == []
