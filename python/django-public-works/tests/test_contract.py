"""The SQL shared with other languages, on the database that they read."""

import re
from datetime import date
from pathlib import Path

import pytest
from django.db import connection
from django.db.models import QuerySet
from django_temporal_core import TemporalRange
from django_temporal_core.models import Source
from townhall.data import load_works

from django_public_works import SCHEMA_CONTRACT_VERSION
from django_public_works.models import Place, Work

CONTRACT = Path(__file__).parents[3] / "contracts" / "public-works" / f"v{SCHEMA_CONTRACT_VERSION}"
#: The types of the parameters, which a server guesses from the driver otherwise.
TYPES = {
    "places": ("date", "text", "text"),
    "works": ("bigint", "date", "text", "text"),
    "sources": ("text",),
}
DAY = date(2020, 6, 1)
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


def places(day, search, nature=None):
    return {row["name"]: row["works"] for row in query("places", day, search, nature)}


def test_places_count_the_works_of_the_day():
    load_works()
    assert places(DAY, None) == {"Ville-Exemple": 2, "Comté": 1, None: 1}
    assert places(DAY, "giratoire,rond point") == {"Ville-Exemple": 1, "Comté": 1}
    assert places(DAY, "giratoire") == {"Comté": 1}
    assert places(date(2019, 1, 1), None) == {}


def test_the_works_of_a_place():
    load_works()
    town = Place.objects.get(code="1").pk
    roundabout, school = sorted(query("works", town, DAY, None, None), key=lambda row: row["id"])
    assert (roundabout["title"], roundabout["program"]) == ("Création d'un rond-point", "Routes")
    assert roundabout["certainly_valid"]
    assert school["source"] == "sample-works"
    assert len(query("works", town, DAY, "rond point", None)) == 1
    (nowhere,) = query("works", None, DAY, None, None)
    assert (nowhere["title"], nowhere["amounts"]) == ("Étude sans lieu", "[]")


def test_the_largest_amounts_come_first():
    load_works()
    town = Place.objects.get(code="1")
    source = Source.objects.get()
    Work.objects.bulk_create(
        Work(source=source, title=f"{n}", place=town, valid=TemporalRange.whole_year(2020))
        for n in range(1000)
    )
    rows = query("works", town.pk, DAY, None, None)
    assert [row["title"] for row in rows[:3]] == [
        "Création d'un rond-point",
        "Réfection de l'école",
        "0",
    ]
    assert (len(rows), rows[0]["total"], rows[-1]["rank"]) == (1000, 1002, 1000)


def test_the_natures_are_not_mixed():
    load_works()
    assert places(DAY, None, "works") == places(DAY, None)
    assert places(DAY, None, "grants") == {}
    assert query("sources", "grants") == query("works", None, DAY, None, "grants") == []
    # The history of a work is not changed that way, but this is only about reading it.
    QuerySet(Work).update(nature="grants")
    assert places(DAY, None, "works") == {}
    assert places(DAY, None, "grants") == places(DAY, None)
    assert [row["nature"] for row in query("sources", "grants")] == ["grants"]


def test_sources_and_kinds():
    load_works()
    (source,) = query("sources", None)
    assert (source["first_day"], source["last_day"]) == (date(2020, 1, 1), date(2021, 12, 31))
    assert {row["code"]: row["is_cost"] for row in query("amount_kinds")} == {
        "planned_cost": True,
        "grant": False,
    }


def test_a_source_that_is_not_published_is_never_read():
    load_works()
    Source.objects.update(is_published=False)
    assert places(DAY, None) == {}
    assert query("works", None, DAY, None, None) == query("sources", None) == []
