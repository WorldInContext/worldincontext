from datetime import date

import pytest
from django.core.management import call_command
from django.db import IntegrityError
from django.urls import reverse
from django_temporal_core import ConflictingVersionError, PartialDate, TemporalRange

from django_organizations.models import Code, Site, SiteKind, Statement

pytestmark = pytest.mark.django_db


@pytest.fixture
def company():
    call_command("demo", verbosity=0)
    return Code.objects.get().organization


def test_facts_follow_the_date(company):
    assert Statement.objects.as_of(date(1980, 1, 1)).get().value == "Moulins Durand"
    assert Statement.objects.as_of(date(2020, 1, 1)).get().value == "Durand Alimentation"
    assert not Statement.objects.as_of(date(1950, 1, 1)).exists()


def test_a_source_says_one_thing_at_a_time_but_sources_can_disagree(company):
    now = Statement.objects.as_of(date(2020, 1, 1)).get()
    said = {"organization": company, "property": now.property, "source": "Test"}
    valid = TemporalRange(date(2010, 1, 1), PartialDate.open())
    Statement.objects.create(origin="other", value="Durand", valid=valid, **said)
    with pytest.raises(ConflictingVersionError):
        Statement.objects.create(origin="demo", value="Durand", valid=valid, **said)


@pytest.mark.parametrize("position", [("91", "0"), ("45", None)])
def test_a_position_is_whole_and_on_earth(company, position):
    with pytest.raises(IntegrityError):
        Site.objects.create(
            organization=company,
            origin="other",
            source="Test",
            kind=SiteKind.objects.get(),
            latitude=position[0],
            longitude=position[1],
            valid=TemporalRange(date(2010, 1, 1), PartialDate.open()),
        )


def test_the_admin_opens(admin_client, company):
    for model in ("organization", "code", "lifespan", "statement", "site", "wantedorganization"):
        url = reverse(f"admin:organizations_{model}_changelist")
        assert admin_client.get(url, {"q": "a"}).status_code == 200
    url = reverse("admin:organizations_organization_change", args=[company.pk])
    assert b"Statements" in admin_client.get(url).content
