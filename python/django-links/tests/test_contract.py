"""The SQL shared with other languages, on the database that they read."""

import re
from datetime import date
from pathlib import Path

import pytest
from django.db import connection
from django_temporal_core.models import Source
from embassy.data import load_links

from django_links import SCHEMA_CONTRACT_VERSION
from django_links.models import Kind, Link

CONTRACT = Path(__file__).parents[3] / "contracts" / "links" / f"v{SCHEMA_CONTRACT_VERSION}"
TYPES = ("text", "text", "date")
pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(connection.vendor != "postgresql", reason="Written for PostgreSQL."),
]


def links(*parameters):
    """Kind, partner, value and whether it is certain, with ``>`` from the party, ``<`` to it."""
    sql = re.sub(
        r"\$(\d)",
        lambda match: f"%(p{match[1]})s::{TYPES[int(match[1]) - 1]}",
        (CONTRACT / "links.sql").read_text().replace("%", "%%"),
    )
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(parameters, 1)})
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    return [
        (
            f"{row['kind']} {'>' if row['is_origin'] else '<'}",
            row["partner_label"],
            row["value"],
            row["certainly_valid"],
        )
        for row in rows
    ]


def test_the_links_of_a_day_in_both_directions():
    load_links()
    union = ("membership >", "Union d'exemple", None, True)
    assert links("country", "north", date(1979, 6, 1)) == [
        union,
        ("exports >", "Île", 2000, True),
        ("exports >", "Sud", 500, True),
        ("exports <", "Sud", 300, True),
    ]
    assert links("country", "north", date(1978, 6, 1)) == [union, ("exports >", "Sud", 400, True)]


def test_a_value_stands_for_five_years():
    load_links()
    assert ("exports >", "Sud", 500, False) in links("country", "north", date(1983, 12, 31))
    assert len(links("country", "north", date(1984, 1, 2))) == 1


def test_a_kind_can_keep_the_last_value_of_each_partner():
    load_links()
    Kind.objects.filter(code="exports").update(keeps_each_last=True)
    Link.objects.get(value=500).retract()
    # The one of 1978 is not hidden by the one of 1979, to another country.
    assert links("country", "north", date(1979, 6, 1))[1:3] == [
        ("exports >", "Île", 2000, True),
        ("exports >", "Sud", 400, False),
    ]
    assert ("exports >", "Sud", 400, False) not in links("country", "north", date(1983, 1, 2))


def test_the_members_of_an_organization():
    load_links()
    north, south = ("membership <", "Nord", None, True), ("membership <", "Sud", None, False)
    assert links("organization", "union", date(1980, 6, 1)) == [north, south]
    assert links("organization", "union", date(1990, 1, 1)) == [north]


def test_a_source_that_is_not_published_is_never_read():
    load_links()
    Source.objects.update(is_published=False)
    assert links("country", "north", date(1979, 6, 1)) == []
