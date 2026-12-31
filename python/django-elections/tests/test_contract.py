"""The SQL shared with other languages, on the database that they read."""

import json
import re
from datetime import date
from pathlib import Path

import pytest
from ballot.data import COUNTRY, NORTH, SOUTH, load_elections
from django.db import connection
from django_temporal_core.models import Source

from django_elections import SCHEMA_CONTRACT_VERSION
from django_elections.models import Result

CONTRACT = Path(__file__).parents[3] / "contracts" / "elections" / f"v{SCHEMA_CONTRACT_VERSION}"
#: The types of the parameters, which a server guesses from the driver otherwise.
TYPES = {"results": ("text", "text", "text", "date"), "result": ("text",) * 3}
pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(connection.vendor != "postgresql", reason="Written for PostgreSQL."),
]


def query(name, *parameters):
    types = TYPES.get(name, ())
    sql = re.sub(
        r"\$(\d)",
        lambda match: f"%(p{match[1]})s::{types[int(match[1]) - 1]}",
        (CONTRACT / f"{name}.sql").read_text().replace("%", "%%"),
    )
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(parameters, 1)})
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def leading(row):
    return [(one["name"], one["votes"]) for one in json.loads(row["leading"])]


def test_elections_say_who_came_first():
    load_elections()
    found = {row["code"]: row for row in query("elections")}
    assert leading(found["sample-1"]) == [("Dominique Modèle", 350)]
    assert leading(found["sample-referendum"]) == [("Oui", 450)]
    assert found["sample-referendum"]["question"] == "Faut-il un exemple ?"
    (first,) = json.loads(found["sample-1"]["leading"])
    assert (first["affiliation"], first["color"]) == ("Parti vert", "#2E9E5B")


def test_an_election_without_a_total_is_still_listed_but_not_one_without_results():
    load_elections()
    for result in Result.objects.filter(place_key=COUNTRY):
        result.retract()
    (row,) = query("elections")
    assert (row["code"], row["voters"], leading(row)) == ("sample-1", None, [])


def test_results_of_an_election_or_of_a_place():
    load_elections()
    places = {row["place_key"]: row for row in query("results", "sample-1", "place", None, None)}
    assert leading(places[NORTH]) == [("Camille Exemple", 200), ("Dominique Modèle", 200)]
    assert places[SOUTH]["voters"] is None
    held = [row["election"] for row in query("results", None, "place", COUNTRY, date(2020, 4, 5))]
    assert sorted(held) == ["sample-1", "sample-referendum"]
    assert query("results", None, "other", COUNTRY, None) == []


def test_the_whole_result_of_a_place():
    load_elections()
    (row,) = query("result", "sample-1", "place", COUNTRY)
    assert [one["votes"] for one in json.loads(row["votes"])] == [350, 300, 100]
    assert (row["blank"], row["spoiled"], row["expressed"]) == (30, 20, 750)
    assert query("result", "sample-2", "place", NORTH) == []


def test_a_source_that_is_not_published_is_never_read():
    load_elections()
    (source,) = query("sources")
    assert source["note"] == "Made up."
    Source.objects.update(is_published=False)
    assert query("elections") == query("sources") == []
    assert query("results", None, "place", COUNTRY, None) == []
    assert query("result", "sample-1", "place", COUNTRY) == []
