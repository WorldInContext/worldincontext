"""The SQL shared with other languages, on the database that they read."""

import re
from pathlib import Path

import pytest
from academy.data import load_biographies
from django.core.management import call_command
from django.db import connection
from django_temporal_core.models import Source

from django_biographies import SCHEMA_CONTRACT_VERSION
from django_biographies.models import Person

CONTRACT = Path(__file__).parents[3] / "contracts" / "biographies" / f"v{SCHEMA_CONTRACT_VERSION}"
#: The types of the parameters, which a server guesses from the driver otherwise.
TYPES = {"person": ("text",), "steps": ("text",), "creations": ("text",)}
pytestmark = pytest.mark.django_db
on_postgresql = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="Written for PostgreSQL."
)


def query(name, *parameters):
    types = TYPES.get(name, ())
    sql = re.sub(
        r"\$(\d)",
        lambda match: f"%(p{match[1]})s::{types[int(match[1]) - 1]}",
        (CONTRACT / f"{name}.sql").read_text(),
    )
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(parameters, 1)})
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


@on_postgresql
def test_a_person_the_steps_and_the_sources():
    load_biographies()
    (ada,) = query("person", "P1")
    assert (ada["name"], ada["born"], ada["valid_to_precision"]) == ("Ada Exemple", "1900", "day")
    steps = {row["kind"]: row for row in query("steps", "P1")}
    in_order = sorted(steps, key=lambda kind: steps[kind]["position"])
    assert in_order == ["birth", "work", "award", "death", "study"]
    assert set(steps) == {"birth", "study", "work", "award", "death"}
    # Nobody knows when: no date is made up.
    assert steps["study"]["valid_from_earliest"] is None
    assert steps["study"]["valid_from_precision"] == "unknown"
    assert {row["code"] for row in query("domains")} == {"sciences", "arts"}
    assert [row["code"] for row in query("sources")] == ["sample-biographies"]
    assert {row["code"] for row in query("creations", "P1")} == {"C1", "C2", "C4"}
    assert {row["code"] for row in query("creation_domains")} == {"sciences", "arts"}
    assert [row["code"] for row in query("creation_sources")] == ["sample-biographies"]

    Source.objects.update(is_published=False)
    assert query("person", "P1") == query("steps", "P1") == query("domains") == []
    assert query("sources") == query("creation_sources") == query("creation_domains") == []
    assert query("creations", "P1") == []


def test_the_demonstration_can_run_twice(capsys):
    call_command("demo")
    call_command("demo")
    assert Person.objects.count() == 2
    assert "Ada Exemple" in capsys.readouterr().out
