"""The SQL shared with other languages, on the database that they read."""

import re
from datetime import date
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection
from django_temporal_core.models import Source
from museum.data import load_sites

from django_heritage import SCHEMA_CONTRACT_VERSION
from django_heritage.models import Site

CONTRACT = Path(__file__).parents[3] / "contracts" / "heritage" / f"v{SCHEMA_CONTRACT_VERSION}"
#: The types of the parameters, which a server guesses from the driver otherwise.
TYPES = {"sites": ("date", "text"), "site": ("bigint", "date"), "sources": ("text",)}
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


def sites(kind, year):
    return {row["name"]: row["certainly_valid"] for row in query("sites", date(year, 6, 1), kind)}


@on_postgresql
def test_the_sites_of_a_day():
    load_sites()
    town, valley = "Vieille ville d'Exemple", "Vallée retirée"
    assert sites("world-heritage", 1970) == {}
    assert sites("world-heritage", 1979) == {town: False}  # Only the year is known.
    assert sites("world-heritage", 1990) == {town: True, valley: True}
    assert sites("world-heritage", 2010) == {town: True}
    assert sites("monument", 1150) == {"Château d'Exemple": False}
    assert sites("monument", 1500) == {"Château d'Exemple": True}


@on_postgresql
def test_a_site_its_kind_and_its_source():
    load_sites()
    day = date(1150, 6, 1)
    (castle,) = query("site", Site.objects.get(code="M1").pk, day)
    assert (castle["kind"], castle["starts_when"]) == ("monument", "built")
    assert (castle["built"], castle["valid_from_precision"]) == ("XIIe siècle", "century")
    assert not castle["certainly_valid"]
    kinds = {row["code"]: row["first_day"] for row in query("kinds")}
    assert kinds == {"world-heritage": date(1979, 1, 1), "monument": date(1101, 1, 1)}
    assert [row["code"] for row in query("sources", "monument")] == ["sample-heritage"]

    Source.objects.update(is_published=False)
    assert sites("monument", 1500) == {}
    assert query("site", castle["id"], day) == query("kinds") == query("sources", "monument") == []


def test_the_demonstration_can_run_twice(capsys):
    call_command("demo")
    call_command("demo")
    assert Site.objects.count() == 3
    assert "Château d'Exemple" in capsys.readouterr().out
