from datetime import date, datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.urls import reverse
from samples.data import load_map, load_sensors

from django_data_coverage import coverage_replaced
from django_data_coverage.audit import AuditField
from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset, Stage
from django_data_coverage.resolver import Availability, resolve

pytestmark = pytest.mark.django_db
WORLD = ["FRA", "DEU", "BRA"]


def record(**changes):
    values = {"domain": "population", "subject_kind": "territory", "subject_key": "FRA"}
    return CoverageRecord(**values | {"stage": Stage.PUBLISHED} | changes)


def population(day, **options):
    return resolve("population", "territory", day, subject_keys=WORLD, **options)


def test_only_france_opens_in_1980_and_2020():
    load_map()
    for year, opens in ((1980, True), (2000, False), (2020, True)):
        found = population(date(year, 1, 1))
        assert list(found) == WORLD
        assert found["FRA"].can("open_profile") is opens
        assert not found["DEU"].can("open_profile")
        assert found["BRA"] == Availability()
    assert found["DEU"].status == "identified"


def test_the_whole_map_takes_two_queries(django_assert_num_queries):
    load_map()
    with django_assert_num_queries(2):
        found = resolve("population", "territory", date(2020, 1, 1))
    assert found.keys() == {"FRA", "DEU"}


def test_reserved_data_is_only_seen_by_its_audience():
    load_map().replace_coverage([record(granularity="country", audience="staff")])
    day = date(2020, 1, 1)
    assert population(day)["FRA"] == Availability()
    assert population(day, audiences=["press"])["FRA"] == Availability()
    assert population(day, audiences=["staff"])["FRA"].can("open_profile")


def test_a_rule_change_applies_at_once():
    load_map()
    CoveragePolicy.objects.all().delete()
    found = population(date(2020, 1, 1))["FRA"]
    assert (found.status, found.capabilities) == ("available", frozenset())


def test_replacing_concerns_one_dataset_and_tells_listeners(django_capture_on_commit_callbacks):
    sensors, territories = load_sensors(), load_map()
    received = []

    def listen(dataset, **kwargs):
        received.append((dataset, dataset.coverage.count()))

    coverage_replaced.connect(listen)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            territories.replace_coverage([])
            assert not received
    finally:
        coverage_replaced.disconnect(listen)
    assert received == [(territories, 0)]
    assert sensors.coverage.count() == 2
    territories.refresh_from_db()
    assert territories.computed_at


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"stage": "ready"}, ValidationError),
        ({"subject_key": ""}, ValidationError),
        ({"valid_from": date(2020, 1, 1), "valid_to": date(2020, 1, 1)}, IntegrityError),
    ],
)
def test_a_wrong_record_leaves_the_former_coverage(changes, error):
    dataset = load_map()
    computed_at = dataset.computed_at
    with pytest.raises(error), transaction.atomic():
        dataset.replace_coverage([record(), record(**changes)])
    assert dataset.coverage.count() == 4
    assert dataset.computed_at == computed_at


def test_misuse_is_refused():
    with pytest.raises(Dataset.DoesNotExist):
        Dataset(code="unsaved", name="Unsaved").replace_coverage([])
    with pytest.raises(TypeError):
        population(datetime(2020, 1, 1))
    with pytest.raises(ProtectedError):
        load_map().delete()


def test_admin(client):
    dataset = load_map()
    user = get_user_model().objects.create_superuser("root")
    client.force_login(user)
    for name in ("dataset", "coveragepolicy", "coveragerecord"):
        assert (
            client.get(reverse(f"admin:django_data_coverage_{name}_changelist")).status_code == 200
        )
    page = client.get(reverse("admin:django_data_coverage_dataset_change", args=[dataset.pk]))
    records = reverse("admin:django_data_coverage_coveragerecord_changelist")
    link = f"{records}?dataset__id__exact={dataset.pk}"
    assert link in page.content.decode()
    assert client.get(link).context["cl"].result_count == 4
    # Coverage is computed: nobody types it in.
    assert client.get(reverse("admin:django_data_coverage_coveragerecord_add")).status_code == 403

    form = {"domain": "population", "capability": "compare", "granularity": ""}
    url = reverse("admin:django_data_coverage_coveragepolicy_add")
    assert client.post(url, form).status_code == 302
    policy = CoveragePolicy.objects.get(capability="compare")
    assert policy.created_by == policy.updated_by == str(user.pk)


@pytest.mark.parametrize(
    "changed",
    [
        {"DJANGO_BOOSTED_AUDIT_USER_FALLBACK": "robot"},
        {"DJANGO_BOOSTED_AUDIT_USER_FORMAT_FIELDS": ("pk", "email")},
        {"DJANGO_BOOSTED_AUDIT_USER_SEPARATOR": "-"},
    ],
)
def test_audit_settings_never_require_a_migration(settings, changed):
    default = AuditField(mode="created").deconstruct()
    for name, value in changed.items():
        setattr(settings, name, value)
    assert AuditField(mode="created").deconstruct() == default


def test_demo_runs_twice(capsys):
    call_command("demo")
    first = capsys.readouterr().out
    call_command("demo")
    assert capsys.readouterr().out == first
    assert "FRA: available (open_profile)" in first
    assert "attic: stale (show_history)" in first
