"""The SQL shared with other languages and the Python resolver must agree on every case."""

import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest
from django.db import connection

from django_data_coverage import SCHEMA_CONTRACT_VERSION
from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset
from django_data_coverage.resolver import resolve

CONTRACT = Path(__file__).parents[3] / "contracts/data-coverage" / f"v{SCHEMA_CONTRACT_VERSION}"
FIXTURES = json.loads((CONTRACT / "fixtures.json").read_text())


@pytest.fixture(autouse=True)
def load(db):
    CoveragePolicy.objects.bulk_create(CoveragePolicy(**row) for row in FIXTURES["policies"])
    dataset = Dataset.objects.create(code="fixtures", name="Fixtures")
    dataset.replace_coverage(CoverageRecord(**row) for row in FIXTURES["records"])


def query(name, *values):
    sql = re.sub(r"\$(\d)", r"%(p\1)s", (CONTRACT / f"{name}.sql").read_text())
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(values, 1)})
        return cursor.fetchall()


@pytest.mark.parametrize("case", FIXTURES["cases"], ids=lambda case: case["name"])
def test_case(case):
    domain, kind, key, day, at = case["parameters"].values()
    day, at = date.fromisoformat(day), datetime.fromisoformat(at)
    keys = None if key is None else [key]
    found = resolve(domain, kind, day, subject_keys=keys, at=at)
    assert {
        key: {"status": value.status, "capabilities": sorted(value.capabilities)}
        for key, value in found.items()
        if value.status != "unavailable"
    } == case["expected"]

    values = (domain, kind, key, day, connection.ops.adapt_datetimefield_value(at))
    rows = {key: {"status": s, "capabilities": []} for key, s in query("status", *values)}
    for key, capability in query("capabilities", *values):
        rows[key]["capabilities"].append(capability)
    assert rows == case["expected"]
