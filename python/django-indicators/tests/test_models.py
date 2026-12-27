from datetime import date
from decimal import Decimal

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.urls import reverse
from django.utils import timezone
from django_boosted.models import AuditMixin
from django_temporal_core import ImmutableHistoryError, TemporalRange
from samples.data import load_factory, load_population, on_day

from django_indicators.models import Observation, ObservationStatus, Series

# Knowledge time is the transaction time, so each step needs its own transaction.
pytestmark = pytest.mark.django_db(transaction=True)

LONG = "12345678901234567890.123456789"
IN_1980, IN_2020 = date(1980, 1, 1), date(2020, 1, 1)


@pytest.fixture
def insee():
    return load_population()[0]


def test_population_of_france_with_its_source(insee):
    for day, value in ((IN_1980, 53731387), (IN_2020, 65269154)):
        observation = insee.observations.as_of(day).get()
        assert observation.value == value
        assert observation.series.source.publisher == "Insee"
        assert observation.published_on == date(2024, 1, 16)
    assert not insee.observations.as_of(date(2000, 1, 1)).exists()


def test_sources_coexist_without_being_mixed(insee):
    figures = Observation.objects.as_of(IN_1980).filter(series__subject=insee.subject)
    assert sorted(o.value for o in figures) == [53731387, 55274184]


def test_revision_keeps_what_was_known(insee):
    before = timezone.now()
    insee.observations.as_of(IN_2020).get().correct(value=65269155, published_on=date(2027, 1, 1))
    assert insee.observations.as_of(IN_2020).get().value == 65269155
    assert insee.observations.as_of(IN_2020, before).get().value == 65269154


def test_zero_and_each_absence_stay_distinct():
    load_factory()
    stored = {
        o.series.dimensions["shift"]: (o.value, o.status)
        for o in Observation.objects.select_related("series")
    }
    assert stored == {
        "day": (0, "reported"),
        "evening": (None, "not_collected"),
        "night": (None, "not_applicable"),
    }


@pytest.mark.parametrize("status", ObservationStatus)
def test_value_is_present_exactly_when_the_status_says_so(insee, status):
    has_value = status in ("reported", "provisional", "estimated", "forecast")
    period = TemporalRange.whole_year(1990)
    good, bad = (1, None) if has_value else (None, 0)
    with pytest.raises(IntegrityError):
        Observation.objects.create(series=insee, valid=period, status=status, value=bad)
    Observation.objects.create(series=insee, valid=period, status=status, value=good)


def test_unknown_status_is_refused(insee):
    with pytest.raises(IntegrityError):
        Observation.objects.create(
            series=insee, valid=TemporalRange.whole_year(1990), status="guess", value=1
        )


def test_a_period_has_one_current_figure_per_series(insee):
    duplicate = Observation(series=insee, valid=on_day(IN_1980), value=1)
    with pytest.raises(ValidationError):
        duplicate.full_clean()
    with pytest.raises(IntegrityError):
        duplicate.save()
    insee.observations.as_of(IN_1980).get().retract()
    Observation.objects.create(series=insee, valid=on_day(IN_1980), value=1)


@pytest.mark.parametrize("value", ["0.10", "0", "-1200", "1500000000000.50", LONG])
def test_value_keeps_the_published_digits(insee, value):
    if value == LONG and connection.vendor == "sqlite":
        pytest.skip("SQLite cannot store it, see the next test")
    created = Observation.objects.create(
        series=insee, valid=TemporalRange.whole_year(1990), value=value
    )
    stored = Observation.objects.get(pk=created.pk)
    assert str(stored.value) == value
    assert str(Observation.objects.get(pk=stored.correct(method=None).pk).value) == value


@pytest.mark.skipif(connection.vendor != "sqlite", reason="only SQLite has this limit")
def test_sqlite_refuses_a_number_it_would_alter(insee):
    with pytest.raises(ValidationError):
        Observation.objects.create(series=insee, valid=TemporalRange.whole_year(1990), value=LONG)


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (0.1, TypeError),
        (Decimal("NaN"), ValidationError),
        (Decimal("Infinity"), ValidationError),
        ("0.1234567890123", ValidationError),
    ],
)
def test_unsafe_numbers_are_refused(insee, value, error):
    with pytest.raises(error):
        Observation.objects.create(series=insee, valid=TemporalRange.whole_year(1990), value=value)
    with pytest.raises(error):
        Observation.objects.bulk_create(
            [Observation(series=insee, valid=TemporalRange.whole_year(1990), value=value)]
        )


def series_like(series, **changes):
    names = ("indicator", "subject", "source", "unit", "population", "dimensions")
    return Series(**{name: getattr(series, name) for name in names} | changes)


@pytest.mark.parametrize(
    "dimensions", [{"shift": "lunch"}, {"sex": "F"}, {"shift": None}, {"shift": ["day"]}, ["shift"]]
)
def test_undeclared_dimensions_are_refused(dimensions):
    load_factory()
    with pytest.raises(ValidationError):
        series_like(Series.objects.first(), dimensions=dimensions).save()


def test_series_identity_is_unique_and_immutable(insee):
    with pytest.raises(IntegrityError), transaction.atomic():
        series_like(insee).save()
    with pytest.raises(IntegrityError):
        Series.objects.bulk_create([series_like(insee, population="No key")])
    series_like(insee, population="Population au 1er janvier, France").save()
    insee.population = "Other"
    with pytest.raises(ImmutableHistoryError):
        insee.save()
    with pytest.raises(ProtectedError):
        insee.delete()


def test_admin_pages(insee, client):
    load_factory()
    client.force_login(get_user_model().objects.create_superuser("root"))
    names = "unit source indicatordefinition dimension dimensionvalue methodversion subject"
    for name in [*names.split(), "series", "observation"]:
        url = f"admin:django_indicators_{name}"
        assert client.get(reverse(f"{url}_changelist")).status_code == 200
        assert client.get(reverse(f"{url}_add")).status_code == 200
    observation = insee.observations.first()
    page = client.get(reverse("admin:django_indicators_observation_change", args=[observation.pk]))
    assert page.status_code == 200
    assert not page.context["has_change_permission"]


def test_admin_adds_a_series_and_a_figure(insee, client):
    client.force_login(get_user_model().objects.create_superuser("root"))
    form = {name: getattr(insee, f"{name}_id") for name in ("indicator", "subject", "source")}
    form |= {"unit": insee.unit_id, "population": "Added by hand", "dimensions": "{}"}
    response = client.post(reverse("admin:django_indicators_series_add"), form)
    assert response.status_code == 302, response.context["errors"]
    again = client.post(reverse("admin:django_indicators_series_add"), form)
    assert "already exists" in again.content.decode()
    series = Series.objects.get(population="Added by hand")
    form = {"series": series.pk, "status": "not_collected", "value": ""}
    for name, day in (("from", "1990-01-01"), ("to", "1991-01-01")):
        form |= {f"valid_{name}_earliest": day, f"valid_{name}_latest": day}
        form[f"valid_{name}_precision"] = "day"
    url = reverse("admin:django_indicators_observation_add")
    refused = client.post(url, form | {"value": "0"})
    assert "The status does not match" in refused.content.decode()
    response = client.post(url, form)
    assert response.status_code == 302, response.context["errors"]
    assert series.observations.get().valid == TemporalRange.whole_year(1990)
    assert "This series already has a figure" in client.post(url, form).content.decode()


def test_admin_corrects_a_figure(insee, admin_client, admin_user):
    figure = insee.observations.as_of(IN_2020).get()
    url = "/admin/django_indicators/observation"
    form = admin_client.get(f"{url}/{figure.pk}/record-correction/").context["adminform"].form
    data = {name: form[name].value() for name in form.fields}
    data = {name: "" if value is None else value for name, value in data.items()}
    response = admin_client.post(
        f"{url}/{figure.pk}/record-correction/", data | {"value": "65269155"}
    )
    assert response.status_code == 302, response.context["errors"]
    assert ">65269155<" in admin_client.get(f"{url}/").text
    corrected = insee.observations.as_of(IN_2020).get()
    assert (corrected.value, corrected.created_by) == (65269155, str(admin_user.pk))
    assert admin_client.get(f"{url}/{figure.pk}/versions-view/").status_code == 200
    assert admin_client.get(f"{url}/{corrected.pk}/record-change/").status_code == 403


def test_admin_shows_the_audit_and_links_to_the_figures(insee, admin_client):
    page = admin_client.get(f"/admin/django_indicators/subject/{insee.subject_id}/change/").text
    link = f"/admin/django_indicators/series/?subject__id__exact={insee.subject_id}"
    assert "Updated by" in page and link in page
    assert "Population" in admin_client.get(link).text


def test_every_model_is_audited():
    assert all(
        issubclass(m, AuditMixin) for m in apps.get_app_config("django_indicators").get_models()
    )


def test_demo_runs_twice(capsys):
    call_command("demo")
    first = capsys.readouterr().out
    call_command("demo")
    assert capsys.readouterr().out == first
    assert "53731387" in first
