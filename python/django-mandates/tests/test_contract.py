"""The SQL shared with other languages must return what the ORM recorded."""

import re
from datetime import date
from pathlib import Path

import pytest
from django.db import connection
from django.utils import timezone
from django_temporal_core.models import Source
from town.data import load_town

from django_mandates import SCHEMA_CONTRACT_VERSION
from django_mandates.models import Person, Term

CONTRACT = Path(__file__).parents[3] / "contracts" / "mandates" / f"v{SCHEMA_CONTRACT_VERSION}"
pytestmark = pytest.mark.django_db(transaction=True)


def holders(day, known_at=None, key="springfield"):
    known_at = known_at and connection.ops.adapt_datetimefield_value(known_at)
    parameters = ("town", key, day, known_at)
    sql = re.sub(r"\$(\d)", r"%(p\1)s", (CONTRACT / "holders.sql").read_text())
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(parameters, 1)})
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    columns = ("role", "person_name", "title", "source", "certainly_valid")
    return [tuple(row[name] for name in columns) for row in rows]


def test_who_was_in_office():
    load_town()
    assert holders(date(2018, 1, 1)) == [
        ("mayor", "Ada Stone", "", "town-hall", True),
        ("mayor", "Ada Stone", "", "gazette", True),
        ("councillor", "Ada Stone", "Roads and bridges", "town-hall", True),
    ]
    # The Gazette only knows the year of the change.
    assert holders(date(2014, 2, 1)) == [
        ("mayor", "Ada Stone", "", "gazette", False),
        ("mayor", "Dora Reed", "", "gazette", False),
    ]
    assert holders(date(2018, 1, 1), key="shelbyville") == []


def test_past_knowledge_and_merged_people():
    load_town()
    before = timezone.now()
    ben = Term.objects.get(person__name="Ben Hill")
    ben.retract()
    today = date(2026, 1, 1)
    assert "Ben Hill" not in {row[1] for row in holders(today)}
    assert "Ben Hill" in {row[1] for row in holders(today, before)}
    real = Person.objects.create(name="Benjamin Hill")
    ben.person.merge_into(real)
    assert "Benjamin Hill" in {row[1] for row in holders(today, before)}


def test_a_source_that_is_not_published_is_never_read():
    load_town()
    Source.objects.filter(code="gazette").update(is_published=False)
    assert {row[3] for row in holders(date(2018, 1, 1))} == {"town-hall"}
