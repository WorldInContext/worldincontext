from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse
from pricing.models import Price, Product, Sales

from django_temporal_core import PartialDate, TemporalRange

pytestmark = pytest.mark.django_db(transaction=True)

SINCE_2020 = TemporalRange(date(2020, 1, 1), PartialDate.open())
VIEWS = ("record_correction", "record_change", "record_retraction")


@pytest.fixture
def price():
    return Price.objects.create(
        product=Product.objects.create(name="Notebook"), amount=Decimal(2), valid=SINCE_2020
    )


def url(name, version):
    model = version._meta.model_name
    return reverse(f"admin:pricing_{model}_{name}", args=[version.pk])


def bound(name, day, precision="day"):
    values = {"earliest": day, "latest": day, "precision": precision}
    return {f"valid_{name}_{part}": value for part, value in values.items()}


def form_for(price, **changes):
    start = bound("from", "2020-01-01")
    return {"product": price.product_id, "amount": "2", **start, **bound("to", "", "open")} | {
        name: str(value) for name, value in changes.items()
    }


def staff_client(client, *codenames):
    user = get_user_model().objects.create_user("editor", is_staff=True)
    user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
    client.force_login(user)
    return user


def test_correct(admin_client, admin_user, price):
    page = admin_client.get(url("record_correction", price))
    assert page.context["adminform"].form["amount"].value() == 2
    response = admin_client.post(url("record_correction", price), form_for(price, amount="3"))
    corrected = Price.objects.current().get()
    assert response.url == url("change", corrected)
    assert "Correction recorded." in admin_client.get(response.url).text
    assert (corrected.amount, corrected.valid) == (3, SINCE_2020)
    assert corrected.record_id == price.record_id
    assert corrected.created_by == str(admin_user.pk)
    price.refresh_from_db()
    assert (price.amount, price.updated_by) == (2, str(admin_user.pk))
    assert price.known_to == corrected.known_from


def test_change(admin_client, price):
    page = admin_client.get(url("record_change", price))
    form = page.context["adminform"].form
    assert "valid_to_precision" not in form.fields
    assert not form["valid_from_precision"].value()
    data = form_for(price, amount="3") | bound("from", "2024-03-01")
    assert admin_client.post(url("record_change", price), data).status_code == 302
    assert Price.objects.as_of(date(2024, 2, 29)).get().amount == 2
    assert Price.objects.as_of(date(2024, 3, 1)).get().amount == 3


def test_retract(admin_client, price):
    assert "Notebook" in admin_client.get(url("record_retraction", price)).text
    assert Price.objects.current().exists()
    admin_client.post(url("record_retraction", price), {"action": "confirm"})
    assert not Price.objects.current().exists()
    assert Price.objects.count() == 1


@pytest.mark.parametrize(
    ("view", "period", "message"),
    [
        ("record_change", bound("from", "2019-01-01"), "range is empty"),
        ("record_change", bound("from", "", "unknown"), "needs a date"),
        ("record_correction", bound("from", "2020-01-01", "year"), "not exactly one year"),
        ("record_correction", bound("to", "2019-01-01"), "range is empty"),
    ],
)
def test_impossible_periods_are_explained(admin_client, price, view, period, message):
    response = admin_client.post(url(view, price), form_for(price) | period)
    assert message in str(response.context["errors"])
    assert Price.objects.get().known_to is None


def test_the_add_form_explains_an_inconsistent_precision(admin_client, price):
    data = form_for(price) | bound("from", "2020-01-01", "year")
    response = admin_client.post(reverse("admin:pricing_price_add"), data)
    assert "not exactly one year" in str(response.context["errors"])


def test_a_conflict_with_another_version_is_explained(admin_client, price):
    price.change(on=date(2024, 1, 1), amount=Decimal(3))
    first = Price.objects.as_of(date(2020, 1, 1)).get()
    response = admin_client.post(url("record_correction", first), form_for(first))
    assert "conflicts" in str(response.context["errors"])
    assert Price.objects.current().count() == 2


def test_a_figure_can_be_corrected_for_the_same_period(admin_client, price):
    figure = Sales.objects.create(product=price.product, units=1, valid=SINCE_2020)
    data = {**form_for(price), "units": "5"}
    assert admin_client.post(url("record_correction", figure), data).status_code == 302
    assert Sales.objects.current().get().units == 5


def test_a_revision_that_is_not_offered_is_refused(admin_client, price):
    figure = Sales.objects.create(product=price.product, units=1, valid=SINCE_2020)
    assert admin_client.get(url("record_change", figure)).status_code == 403
    assert url("record_change", figure) not in admin_client.get(url("change", figure)).text


@pytest.mark.parametrize("view", VIEWS)
def test_a_replaced_version_cannot_be_revised(admin_client, price, view):
    price.correct(amount=Decimal(3))
    data = form_for(price) | {"action": "confirm"}
    assert admin_client.post(url(view, price), data).url == url("versions_view", price)
    assert Price.objects.count() == 2
    assert url(view, price) not in admin_client.get(url("change", price)).text


def test_versions_list_the_whole_history_of_a_fact(admin_client, price):
    price.correct(amount=Decimal(3))
    other = Product.objects.create(name="Pen")
    Price.objects.create(product=other, amount=1, valid=SINCE_2020)
    page = admin_client.get(url("versions_view", price))
    assert [version.amount for version in page.context["cl"].result_list] == [3, 2]


def test_state_filter(admin_client, price):
    price.correct(amount=Decimal(3))
    changelist = reverse("admin:pricing_price_changelist")
    for state, amounts in (("current", [3]), ("past", [2]), ("", [3, 2])):
        page = admin_client.get(changelist, {"state": state} if state else {})
        assert [version.amount for version in page.context["cl"].result_list] == amounts


@pytest.mark.parametrize(
    ("codenames", "allowed"),
    [
        (["view_price"], []),
        (["view_price", "add_price"], []),
        (["change_price"], ["record_retraction"]),
        (["add_price", "change_price"], list(VIEWS)),
    ],
)
def test_revisions_need_permissions(client, price, codenames, allowed):
    staff_client(client, *codenames)
    detail = client.get(url("change", price))
    assert "_save" not in detail.text
    for view in VIEWS:
        expected = view in allowed
        assert (url(view, price) in detail.text) == expected
        assert client.get(url(view, price)).status_code == (200 if expected else 403)
        if not expected:
            data = form_for(price) | {"action": "confirm"}
            assert client.post(url(view, price), data).status_code == 403
    assert Price.objects.get().known_to is None


def test_versions_can_neither_be_edited_nor_deleted(admin_client, price):
    assert admin_client.post(url("change", price), form_for(price)).status_code == 403
    assert admin_client.post(url("delete", price), {"post": "yes"}).status_code == 403


def test_related_link_needs_the_permission_to_view_the_rows(client, price):
    user = staff_client(client, "view_product")
    detail = reverse("admin:pricing_product_change", args=[price.product_id])
    link = f"{reverse('admin:pricing_price_changelist')}?product__id__exact={price.product_id}"
    assert link not in client.get(detail).text
    user.user_permissions.add(Permission.objects.get(codename="view_price"))
    assert link in client.get(detail).text
    assert "Notebook" in client.get(link).text
