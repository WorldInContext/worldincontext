import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from townhall.data import load_works

from django_public_works.models import AmountKind, Place, Work

pytestmark = pytest.mark.django_db
AMOUNT = {"kind": "planned_cost", "value": "1.50", "currency": "EUR", "with_tax": None}


@pytest.fixture
def works():
    return load_works()


def test_a_correction_keeps_the_history_and_the_search(works):
    corrected = works[0].correct(title="Mini-giratoire à l'entrée")
    assert corrected.title_search == "mini giratoire a l entree"
    assert corrected.amounts == works[0].amounts
    versions = Work.objects.filter(record_id=corrected.record_id)
    assert versions.count() == 2
    assert versions.current().get() == corrected


@pytest.mark.parametrize(
    ("amounts", "reason"),
    [
        ({}, "must be a list"),
        ([{"kind": "planned_cost"}], "nothing else"),
        ([AMOUNT | {"kind": "bribe"}], "Unknown kind"),
        ([AMOUNT, AMOUNT], "same kind"),
        ([AMOUNT | {"value": 1.5}], "exact amount"),
        ([AMOUNT | {"value": "NaN"}], "exact amount"),
        ([AMOUNT | {"currency": "euros"}], "ISO 4217"),
        ([AMOUNT | {"with_tax": "yes"}], "with_tax"),
    ],
)
def test_amounts_say_what_they_are(works, amounts, reason):
    work = works[0]
    work.amounts = amounts
    with pytest.raises(ValidationError, match=reason):
        work.clean()


def test_the_database_refuses_half_a_point_and_half_a_code(works):
    for wrong in ({"latitude": 1}, {"latitude": 91, "longitude": 0}):
        with pytest.raises(IntegrityError), transaction.atomic():
            Place.objects.create(scheme="sample", code="x", level="address", **wrong)
    for wrong in ({"owner_code": "123"}, {"category_scheme": "cpv"}, {"title": ""}):
        with pytest.raises(IntegrityError), transaction.atomic():
            works[0].correct(**wrong)
    assert Work.objects.current().count() == 5


def test_the_admin_shows_and_corrects_works(works, client):
    client.force_login(get_user_model().objects.create_superuser("root"))
    page = client.get("/admin/django_public_works/work/?q=giratoire").content.decode()
    assert "planned_cost: 5000 EUR" in page
    assert "Réfection" not in page
    for path in (f"work/{works[0].pk}/change/", "place/", "source/", "amountkind/"):
        assert client.get(f"/admin/django_public_works/{path}").status_code == 200
    kind = AmountKind.objects.first()
    url = f"/admin/django_public_works/amountkind/{kind.pk}/delete/"
    assert client.get(url).status_code == 403
