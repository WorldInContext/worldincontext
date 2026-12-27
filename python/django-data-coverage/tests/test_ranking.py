"""The SQL shared with other languages and ``SourceRanking`` must agree on every case."""

import json
import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.urls import reverse

from django_data_coverage import SCHEMA_CONTRACT_VERSION
from django_data_coverage.models import Dataset, SourceRule
from django_data_coverage.ranking import SourceRanking

CONTRACT = Path(__file__).parents[3] / "contracts/data-coverage" / f"v{SCHEMA_CONTRACT_VERSION}"
FIXTURES = json.loads((CONTRACT / "ranking.json").read_text())
pytestmark = pytest.mark.django_db


@pytest.fixture
def rules():
    codes = {row["dataset"] for row in FIXTURES["rules"]}
    datasets = {code: Dataset.objects.create(code=code, name=code) for code in codes}
    return SourceRule.objects.bulk_create(
        SourceRule(**row | {"dataset": datasets[row["dataset"]]}) for row in FIXTURES["rules"]
    )


@pytest.mark.parametrize("case", FIXTURES["cases"], ids=lambda case: case["name"])
def test_case(case, rules):
    subject = (case["domain"], case["subject_kind"], case["subject_key"])
    found = SourceRanking(*subject[:2]).rank(subject[2], case["codes"])
    assert [[s.code, s.role, s.authority] for s in found] == case["expected"]
    assert found[0].is_official is (case["expected"][0][2] == "official")

    sql = re.sub(r"\$(\d)", r"%(p\1)s", (CONTRACT / "source_rules.sql").read_text())
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(subject, 1)})
        rows = [row[:3] for row in cursor.fetchall() if row[0] in case["codes"]]
    ranked = [source for source in found if source.authority]
    assert [row[:2] for row in rows] == [(s.code, s.authority) for s in ranked]
    assert [row[2] for row in rows][1:] == [s.role for s in ranked][1:]


def test_ranking_many_subjects_takes_one_query(rules, django_assert_num_queries):
    with django_assert_num_queries(1):
        ranking = SourceRanking("population", "territory")
        assert [ranking.rank(key, ["world"])[0].code for key in "ABC"] == ["world"] * 3
    assert ranking.rank("FRA", []) == []


def test_a_dataset_has_one_place_for_a_subject(rules):
    rule = SourceRule.objects.get(subject_key="FRA")
    rule.pk = None
    rule._state.adding = True
    with pytest.raises(IntegrityError), transaction.atomic():
        rule.save()


def test_an_administrator_changes_the_order(client, rules):
    client.force_login(get_user_model().objects.create_superuser("root"))
    page = client.get(reverse("admin:django_data_coverage_sourcerule_changelist"))
    assert page.status_code == 200
    rule = SourceRule.objects.get(subject_key="", domain="population", authority="community")
    url = reverse("admin:django_data_coverage_sourcerule_change", args=[rule.pk])
    form = {name: getattr(rule, name) for name in ("domain", "subject_kind", "subject_key")}
    form |= {"dataset": rule.dataset_id, "authority": "community", "position": -5}
    assert client.post(url, form | {"support": "enrichment"}).status_code == 302
    ranked = SourceRanking("population", "territory").rank("DEU", ["world", "atlas"])
    assert ranked[0].code == "atlas"
