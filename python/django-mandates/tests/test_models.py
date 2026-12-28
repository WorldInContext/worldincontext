from datetime import date

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django_boosted.models import AuditMixin
from town.data import load_town

from django_mandates.models import Person, Term
from django_mandates.names import name_words, same_name

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("one", "other", "expected"),
    [
        ("Hélène DUPONT-ÉTIENNE", "dupont etienne helene", True),
        ("John F. Kennedy", "John Kennedy", True),
        ("Ada Stone", "Ada Reed", False),
        ("Stone", "Ada Stone", False),
        ("Αλέξης Τσίπρας", "ΑΛΈΞΗΣ ΤΣΊΠΡΑΣ", True),
        ("", "", False),
    ],
)
def test_names(one, other, expected):
    assert same_name(name_words(one), name_words(other)) is expected


def test_merging_people_never_makes_a_chain():
    a, b, c = (Person.objects.create(name=name) for name in "abc")
    a.merge_into(b)
    b.merge_into(c)
    assert {p.same_as for p in Person.objects.filter(name__in="ab")} == {c}
    c.merge_into(a)  # Already the same: nothing changes.
    assert Person.objects.get(name="c").same_as is None
    c.same_as = Person.objects.create(name="d")
    with pytest.raises(ValidationError, match="point to this one"):
        c.full_clean()
    with pytest.raises(ValidationError, match="already point to"):
        Person(name="e", same_as=a).full_clean()


def test_no_private_data_is_kept():
    allowed = {"id", "name", "given_name", "family_name", "same_as"}
    audit = {field.name for field in AuditMixin._meta.fields}
    assert {field.name for field in Person._meta.concrete_fields} - audit == allowed


def test_the_admin_shows_every_model(client):
    load_town()
    user = get_user_model().objects.create_superuser("root", password="x")
    client.force_login(user)
    for model in apps.get_app_config("django_mandates").get_models():
        assert issubclass(model, AuditMixin)
        name = f"admin:django_mandates_{model._meta.model_name}"
        url = reverse(f"{name}_changelist")
        assert client.get(url, {"q": "Stone"} if model is Person else {}).status_code == 200
        if row := model.objects.first():
            assert client.get(reverse(f"{name}_change", args=[row.pk])).status_code == 200


def test_the_demo_runs_twice(capsys):
    for _ in range(2):
        call_command("demo")
        assert "2026-01-01\n  Ben Hill, Mayor of Springfield" in capsys.readouterr().out
    assert Term.objects.as_of(date(2010, 1, 1)).count() == 1
