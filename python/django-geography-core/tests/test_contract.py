"""The SQL read by other languages must satisfy the shared fixtures on Django's tables."""

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from django.contrib.gis.geos import GEOSGeometry
from django.db import connection
from django_temporal_core import PartialDate, TemporalRange

from django_geography_core import SCHEMA_CONTRACT_VERSION
from django_geography_core.models import GeometryVersion, Perspective, Territory, TerritoryName

CONTRACT = (
    Path(__file__).parents[3] / "contracts" / "geography-core" / f"v{SCHEMA_CONTRACT_VERSION}"
)
FIXTURES = json.loads((CONTRACT / "fixtures.json").read_text())


def bound(earliest, latest, precision):
    return PartialDate(
        earliest and date.fromisoformat(earliest), latest and date.fromisoformat(latest), precision
    )


def common(row):
    return {
        "id": row["id"],
        "territory_id": FIXTURES["territories"][row["territory"]],
        "source": "fixture",
        "valid": TemporalRange(bound(*row["from"]), bound(*row["to"])),
        "known_from": datetime.fromisoformat(row["known_from"]),
        "known_to": row["known_to"] and datetime.fromisoformat(row["known_to"]),
    }


@pytest.fixture
def world(db):
    assert FIXTURES["contract_version"] == SCHEMA_CONTRACT_VERSION
    for label, pk in FIXTURES["territories"].items():
        Territory.objects.create(pk=pk, label=label)
    views = {k: Perspective.objects.create(key=k, name=k) for k in FIXTURES["perspectives"]}
    GeometryVersion.objects.bulk_create(
        GeometryVersion(
            perspective=views[row["perspective"]],
            geometry=GEOSGeometry(row["wkt"], srid=4326),
            **common(row),
        )
        for row in FIXTURES["geometries"]
    )
    TerritoryName.objects.bulk_create(
        TerritoryName(language=row["language"], name=row["name"], **common(row))
        for row in FIXTURES["names"]
    )


@pytest.mark.parametrize("query", FIXTURES["queries"], ids=lambda query: query["name"])
def test_map(world, query):
    valid_at = date.fromisoformat(query["valid_at"])
    known_at = query["known_at"] and datetime.fromisoformat(query["known_at"])
    sql = (CONTRACT / "map.sql").read_text()
    with connection.cursor() as cursor:
        # PREPARE runs the file unchanged, with its $n parameters.
        cursor.execute(f"PREPARE map (date, timestamptz, text, text) AS {sql}")
        try:
            cursor.execute(
                "EXECUTE map (%s, %s, %s, %s)",
                [valid_at, known_at, query["perspective"], query["language"]],
            )
            rows = cursor.fetchall()
        finally:
            cursor.execute("DEALLOCATE map")
    labels = {pk: label for label, pk in FIXTURES["territories"].items()}
    actual = [[pk, labels[str(territory)], sure, names] for territory, pk, sure, names, _ in rows]
    assert actual == query["expected"]

    orm = GeometryVersion.objects.as_of(valid_at, known_at).with_certainty(valid_at)
    orm = orm.filter(perspective__key=query["perspective"]).order_by("id")
    assert list(orm.values_list("id", "certainly_valid")) == [(r[0], r[2]) for r in actual]
