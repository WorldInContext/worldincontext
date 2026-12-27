from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django_boosted.models import AuditMixin
from pricing.models import Price, Product

from django_temporal_core import PartialDate, StaleVersionError, TemporalRange
from django_temporal_core.audit import AuditedModel, AuditField

pytestmark = pytest.mark.django_db(transaction=True)

SINCE_2020 = TemporalRange(date(2020, 1, 1), PartialDate.open())


@pytest.fixture
def act_as(monkeypatch):
    def switch(user):
        monkeypatch.setattr("django_boosted.models.fields.get_current_user", lambda: user)

    return switch


@pytest.fixture
def ann():
    return get_user_model().objects.create_user("ann", "ann@example.com")


@pytest.fixture
def bob():
    return get_user_model().objects.create_user("bob")


@pytest.fixture
def price(act_as, ann):
    act_as(ann)
    return Price.objects.create(
        product=Product.objects.create(name="Notebook"), amount=Decimal(2), valid=SINCE_2020
    )


def test_versions_store_the_key_of_the_user_and_no_name(price, ann):
    assert isinstance(price, AuditMixin)
    stored = Price.objects.get()
    assert stored.created_by == stored.updated_by == price.created_by == str(ann.pk)
    assert stored.created_at and stored.updated_at


def test_each_version_keeps_its_own_author(price, act_as, ann, bob):
    act_as(bob)
    corrected = price.correct(amount=Decimal(3))
    old = Price.objects.get(pk=price.pk)
    assert (old.created_by, old.updated_by) == (str(ann.pk), str(bob.pk))
    assert old.updated_at == price.updated_at > old.created_at
    assert price.updated_by == str(bob.pk)
    assert corrected.created_by == corrected.updated_by == str(bob.pk)
    assert corrected.created_at > old.created_at


def test_retracting_records_who_did_it(price, act_as, bob):
    act_as(bob)
    price.retract()
    assert Price.objects.get().updated_by == str(bob.pk)


def test_a_script_is_not_mistaken_for_the_previous_user(price, act_as, ann):
    act_as(None)
    price.retract()
    stored = Price.objects.get()
    assert (stored.created_by, stored.updated_by) == (str(ann.pk), None)


def test_a_refused_revision_leaves_the_audit_as_it_was(price, act_as, ann, bob):
    stale = Price.objects.get()
    price.retract()
    before = stale.updated_at
    act_as(bob)
    with pytest.raises(StaleVersionError):
        stale.retract()
    assert (stale.updated_by, stale.updated_at) == (str(ann.pk), before)


def test_bulk_create_records_the_author(price, ann):
    version = Price(product=price.product, amount=1, valid=SINCE_2020)
    Price.objects.bulk_create([version])
    assert Price.objects.get(pk=version.pk).created_by == str(ann.pk)


def test_the_audit_cannot_be_forged_by_a_revision(price):
    with pytest.raises(TypeError):
        price.correct(created_by="someone")


def test_migrations_do_not_depend_on_the_settings_of_the_project():
    plain = AuditedModel._meta.get_field("created_by").deconstruct()
    with override_settings(DJANGO_BOOSTED_AUDIT_USER_FALLBACK="robot"):
        custom = AuditField(format_fields=("email",), separator="-", mode="created")
    assert custom.default == "robot"
    assert custom.deconstruct()[1:] == plain[1:]
    assert plain[1] == "django.db.models.CharField"
