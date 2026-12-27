"""The ORM and the SQL shared with other languages must agree on the shared fixtures."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from django.db import connection
from pricing.models import Price, Product

from django_temporal_core import SCHEMA_CONTRACT_VERSION, PartialDate, TemporalRange

CONTRACT = Path(__file__).parents[3] / "contracts" / "temporal-core" / f"v{SCHEMA_CONTRACT_VERSION}"
FIXTURES = json.loads((CONTRACT / "fixtures.json").read_text())


def bound(earliest, latest, precision):
    return PartialDate(
        earliest and date.fromisoformat(earliest), latest and date.fromisoformat(latest), precision
    )


@pytest.fixture
def versions(db):
    assert FIXTURES["contract_version"] == SCHEMA_CONTRACT_VERSION
    product = Product.objects.create(name="Notebook")
    record_id = Price._meta.get_field("record_id").get_default()
    Price.objects.bulk_create(
        Price(
            id=version["id"],
            record_id=record_id,
            product=product,
            amount=1,
            valid=TemporalRange(bound(*version["from"]), bound(*version["to"])),
            known_from=datetime.fromisoformat(version["known_from"]),
            known_to=version["known_to"] and datetime.fromisoformat(version["known_to"]),
        )
        for version in FIXTURES["versions"]
    )


@pytest.mark.parametrize("query", FIXTURES["queries"], ids=lambda query: query["name"])
def test_orm_and_sql_agree(versions, query):
    valid_at = date.fromisoformat(query["valid_at"])
    known_at = query["known_at"] and datetime.fromisoformat(query["known_at"])
    expected = [tuple(row) for row in query["expected"]]

    orm = Price.objects.as_of(valid_at, known_at).with_certainty(valid_at).order_by("id")
    assert list(orm.values_list("id", "certainly_valid")) == expected

    sql = (CONTRACT / "as_of.sql").read_text().replace("{table}", Price._meta.db_table)
    sql = sql.replace("$1", "%(valid_at)s").replace("$2", "%(known_at)s")
    known_at = known_at and connection.ops.adapt_datetimefield_value(known_at)
    with connection.cursor() as cursor:
        cursor.execute(sql, {"valid_at": valid_at, "known_at": known_at})
        assert [(pk, bool(certain)) for pk, certain in cursor.fetchall()] == expected
