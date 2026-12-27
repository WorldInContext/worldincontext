from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from django_data_coverage.gaps import missing_periods
from django_data_coverage.models import CoverageGap, CoverageRecord, Dataset

pytestmark = pytest.mark.django_db


def year(number):
    return date(number, 1, 1)


def cover(code, *periods, **changes):
    values = {"domain": "population", "subject_kind": "territory", "subject_key": "FRA"}
    values |= {"granularity": "country", "stage": "published"} | changes
    Dataset.objects.create(code=code, name=code).replace_coverage(
        CoverageRecord(valid_from=start, valid_to=end, **values) for start, end in periods
    )


def gaps(*expected, **options):
    return list(missing_periods("population", "territory", expected, **options))


def test_the_sources_fill_the_gaps_of_each_other():
    cover("first", (year(1960), year(1970)), (year(1990), None))
    cover("second", (year(1965), year(1980)))
    assert gaps(("FRA", year(1950), year(2020)), ("DEU", None, None)) == [
        ("FRA", year(1950), year(1960)),
        ("FRA", year(1980), year(1990)),
        ("DEU", None, None),
    ]
    assert gaps(("FRA", year(1962), year(1975)), ("FRA", year(1995), None)) == []


def test_only_published_and_complete_data_fills_a_gap():
    whole = (None, None)
    cover("announced", whole, stage="announced")
    cover("partial", whole, is_complete=False)
    cover("cities", whole, granularity="city")
    expected = ("FRA", year(1950), year(2020))
    assert gaps(expected, granularity="country") == [expected]
    assert gaps(expected) == []


def test_the_list_of_gaps_is_read_only(client):
    CoverageGap.objects.create(
        domain="population", subject_kind="territory", subject_key="FRA", label="France"
    )
    client.force_login(get_user_model().objects.create_superuser("root"))
    page = client.get(reverse("admin:django_data_coverage_coveragegap_changelist"))
    assert "France" in page.content.decode()
    assert client.get(reverse("admin:django_data_coverage_coveragegap_add")).status_code == 403
