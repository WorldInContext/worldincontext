from datetime import timedelta
from io import StringIO

import pytest
from catalogue.pipelines import Parts, PriceList
from django.core.management import CommandError, call_command
from django.urls import reverse
from django.utils import timezone

from django_data_bridge import in_order
from django_data_bridge.checks import check_pipelines
from django_data_bridge.engine import create_batch, create_run, execute, next_run, start_everything
from django_data_bridge.models import Batch, PipelineState, RecordedFact, Run
from django_data_bridge.pipelines import Pipeline
from django_data_bridge.schedule import due_pipelines, freshness, refresh

pytestmark = pytest.mark.django_db(transaction=True)

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


class Empty:
    def apply(self, changes, targets):
        return {}, {}


def fake(name, **attributes):
    """A pipeline whose facts are in ``content``, or that fails if there are none."""

    def facts(self, records, dataset):
        from data_bridge import Fact

        if not self.content:
            raise ValueError(f"{name} is closed")
        return [Fact("one", self.content[-1])]

    values = {"code": name, "name": name, "content": ["1"], "facts": facts}
    values["get_sink"] = lambda self: Empty()
    return type(name, (Pipeline,), values | attributes)


@pytest.fixture
def declare(monkeypatch):
    def declare(*classes):
        found = {one.code: one() for one in classes}
        for module in ("pipelines", "engine", "schedule", "admin", "checks"):
            monkeypatch.setattr(f"django_data_bridge.{module}.get_pipelines", lambda: found)
        command = "django_data_bridge.management.commands.run_pipeline.get_pipelines"
        monkeypatch.setattr(command, lambda: found)
        PipelineState.objects.all().delete()
        for code in found:
            PipelineState.objects.create(code=code, name=code)

    return declare


def runs():
    return list(Run.objects.order_by("pk").values_list("pipeline__code", "status"))


def level(code, pipeline, now=None):
    return freshness(PipelineState.objects.with_activity().get(code=code), pipeline(), now).level


def test_the_order_follows_the_dependencies(declare):
    declare(
        fake("figures", needs=("map",), after=("past",), followed_by=("summary",)),
        fake("past", followed_by=("best",)),
        fake("best"),
        fake("map", followed_by=("best",)),
        fake("summary"),
    )
    assert in_order(["figures", "past", "map"]) == ["past", "map", "figures", "best", "summary"]
    # What is not requested does not come with it, except what follows.
    assert in_order(["figures"]) == ["figures", "summary"]


def test_a_summary_ends_every_batch_that_changed_something(declare):
    content = ["1"]
    declare(
        fake("summary", follows_everything=True),
        fake("map", content=content, refresh_every=DAY, followed_by=("best",)),
        fake("best"),
        fake("closed", content=[]),
    )
    assert in_order(["map"]) == ["map", "best", "summary"]
    assert in_order(["summary"]) == ["summary"]
    assert in_order([]) == []
    assert check_pipelines(None) == []
    call_command("run_pipeline", "map", stdout=StringIO())
    assert runs()[-1] == ("summary", "succeeded")
    # Nothing to add up when nothing succeeded, or when nothing changed.
    execute(next_run(failed := create_batch(["closed"])))
    assert next_run(failed) is None
    assert runs()[-1] == ("summary", "skipped")
    refresh(timezone.now() + 2 * DAY)
    assert runs()[-3:] == [("map", "succeeded"), ("best", "skipped"), ("summary", "skipped")]


def test_pipelines_that_wait_for_each_other_are_reported(declare):
    declare(fake("a", needs=("b",)), fake("b", after=("a",)))
    assert [error.id for error in check_pipelines(None)] == ["data_bridge.E003"]
    declare(fake("a", needs=("b",)))
    assert [error.id for error in check_pipelines(None)] == ["data_bridge.E002"]


def test_one_request_loads_everything_once_and_a_failure_does_not_stop_it(declare):
    declare(
        fake("map", followed_by=("best",)),
        fake("closed", content=[], followed_by=("best",)),
        fake("needy", needs=("closed",)),
        fake("best"),
    )
    batch = start_everything()
    assert runs() == [
        ("map", "succeeded"),
        ("closed", "failed"),
        ("needy", "skipped"),
        ("best", "succeeded"),
    ]
    assert Run.objects.get(pipeline__code="needy").step == "Needs first: closed"
    assert batch.reason == "everything"


def test_everything_is_not_requested_twice(declare):
    declare(fake("map"))
    create_run("map")
    assert start_everything() is None


def test_nothing_starts_by_itself_in_an_empty_database(declare):
    declare(fake("map", refresh_every=DAY), fake("other", refresh_every=DAY))
    assert refresh() is None
    # Trying one source does not load the others.
    call_command("run_pipeline", "map", stdout=StringIO())
    assert refresh() is None
    assert due_pipelines(timezone.now() + 2 * DAY) == ["map"]


def test_each_source_has_its_rhythm(declare):
    declare(fake("daily", refresh_every=DAY), fake("weekly", refresh_every=7 * DAY), fake("fixed"))
    start_everything()
    now = timezone.now()
    assert due_pipelines(now) == []
    assert due_pipelines(now + 2 * DAY) == ["daily"]
    assert sorted(due_pipelines(now + 8 * DAY)) == ["daily", "weekly"]
    PipelineState.objects.filter(code="daily").update(refresh_days=0)
    PipelineState.objects.filter(code="fixed").update(refresh_days=5)
    assert sorted(due_pipelines(now + 8 * DAY)) == ["fixed", "weekly"]


def test_a_failure_is_tried_again_less_and_less_often(declare):
    content = []
    pipeline = fake("closed", content=content)
    declare(pipeline)
    start_everything()
    now = timezone.now()
    assert due_pipelines(now + HOUR / 2) == []
    assert due_pipelines(now + HOUR) == ["closed"]
    assert level("closed", pipeline) == "failing"
    execute(create_run("closed"))
    assert due_pipelines(now + 1.5 * HOUR) == []
    assert due_pipelines(now + 2.5 * HOUR) == ["closed"]
    for _ in range(12):
        execute(create_run("closed"))
    assert due_pipelines(now + 1.1 * DAY) == ["closed"]
    content.append("1")
    execute(create_run("closed"))
    assert level("closed", pipeline) == "fresh"
    assert due_pipelines(now + 9 * DAY) == []


def test_a_new_declaration_updates_an_existing_database(declare):
    declare(fake("map"))
    start_everything()
    assert due_pipelines() == []
    declare_again = fake("map", revision=2), fake("new"), fake("blocked", needs=("closed",))
    declared = PipelineState.objects.get(code="map").signature
    RecordedFact.objects.all().delete()
    Run.objects.all().delete()
    declare(*declare_again, fake("closed", content=[]))
    PipelineState.objects.filter(code="map").update(signature=declared, published_at=timezone.now())
    refresh()
    assert dict(runs()) == {
        "map": "succeeded", "new": "succeeded", "closed": "failed", "blocked": "skipped",
    }  # fmt: skip
    # Until the source it needs is due again, there is nothing to try.
    assert due_pipelines() == []


def test_a_refresh_that_changes_nothing_stops_there(declare):
    content = ["1"]
    declare(fake("map", content=content, refresh_every=DAY, followed_by=("best",)), fake("best"))
    start_everything()
    refresh(timezone.now() + 2 * DAY)
    assert runs()[2:] == [("map", "succeeded"), ("best", "skipped")]
    content.append("2")
    refresh(timezone.now() + 2 * DAY)
    assert runs()[4:] == [("map", "succeeded"), ("best", "succeeded")]
    # A person who runs it may have changed something else.
    call_command("run_pipeline", "map", stdout=StringIO())
    assert runs()[6:] == [("map", "succeeded"), ("best", "succeeded")]


def test_a_lost_run_does_not_block_the_others(declare):
    declare(fake("map", max_duration=HOUR), fake("other"))
    now = timezone.now()
    batch = create_batch(["map", "other"])
    Run.objects.filter(pk=next_run(batch).pk).update(status="running", started_at=now)
    refresh(now + HOUR / 2)
    assert runs() == [("map", "running"), ("other", "queued")]
    # The worker died: the run is given up, and the batch goes on.
    refresh(now + 1.1 * HOUR)
    assert runs() == [("map", "failed"), ("other", "succeeded")]


def test_a_batch_that_lost_its_task_is_resumed(declare):
    declare(fake("map"))
    create_batch(["map"])
    refresh(timezone.now() + HOUR / 2)
    assert runs() == [("map", "queued")]
    refresh(timezone.now() + 1.1 * HOUR)
    assert runs() == [("map", "succeeded")]


def test_a_source_that_is_not_refreshed_is_late(declare):
    pipeline = fake("map", refresh_every=DAY)
    declare(pipeline)
    assert level("map", pipeline) == "never"
    start_everything()
    now = timezone.now()
    assert level("map", pipeline, now + 1.5 * DAY) == "fresh"
    assert level("map", pipeline, now + 2.5 * DAY) == "late"


def test_the_commands(declare):
    declare(fake("map", refresh_every=DAY), fake("closed", content=[]), fake("last"))
    out = StringIO()
    with pytest.raises(CommandError, match="closed is closed"):
        call_command("run_pipeline", "--all", stdout=out, stderr=StringIO())
    assert "last: 1 created" in out.getvalue()
    assert Batch.objects.get().reason == "everything"
    call_command("refresh_pipelines", stdout=out)
    assert "Nothing to start." in out.getvalue()
    PipelineState.objects.filter(code="map").update(published_at=timezone.now() - 2 * DAY)
    call_command("refresh_pipelines", stdout=out)
    assert "Requested: map" in out.getvalue()


def test_the_admin_loads_everything_and_shows_how_fresh_it_is(admin_client, declare):
    declare(fake("map", refresh_every=7 * DAY), fake("closed", content=[]), fake("best"))
    listing = reverse("admin:django_data_bridge_pipelinestate_changelist")
    page = reverse("admin:django_data_bridge_pipelinestate_load_everything_view")
    empty = admin_client.get(listing).text
    assert page in empty
    assert "never loaded" in empty
    assert "There is no data yet" in empty
    assert not Run.objects.exists()
    assert "in the right order" in admin_client.get(page).text
    assert not Run.objects.exists()
    response = admin_client.post(page, {"action": "confirm"})
    batch = Batch.objects.get()
    assert response.url.endswith(f"?batch__id__exact={batch.pk}")
    assert batch.created_by
    assert "succeeded" in admin_client.get(response.url).text.lower()
    assert "3 of 3" in admin_client.get(reverse("admin:django_data_bridge_batch_changelist")).text

    shown = admin_client.get(listing).text
    assert "The last import failed: closed." in shown
    assert "There is no data yet" not in shown
    assert "up to date" in shown
    assert "every 7 days" in shown
    state = PipelineState.objects.get(code="map")
    change = reverse("admin:django_data_bridge_pipelinestate_change", args=[state.pk])
    assert admin_client.post(change, {"refresh_days": "3", "name": "x"}).status_code == 302
    state.refresh_from_db()
    assert (state.refresh_days, state.name) == (3, "map")
    PipelineState.objects.filter(code="map").update(published_at=timezone.now() - 9 * DAY)
    assert "Late: map." in admin_client.get(listing).text
    Run.objects.update(status="queued")
    assert "Imports in progress: 3 left." in admin_client.get(listing).text
    admin_client.post(page, {"action": "confirm"})
    assert Batch.objects.count() == 1


def test_loading_everything_needs_the_permission_to_run(client, django_user_model):
    user = django_user_model.objects.create_user("reader", password="x", is_staff=True)
    client.force_login(user)
    page = reverse("admin:django_data_bridge_pipelinestate_load_everything_view")
    assert client.post(page, {"action": "confirm"}).status_code == 403
    assert not Batch.objects.exists()


def test_the_signature_follows_the_edition(monkeypatch):
    before = Parts().signature(), PriceList().signature()
    assert before == (Parts().signature(), PriceList().signature())
    monkeypatch.setenv("DATA_BRIDGE_PARTS_VERSION", "2")
    assert Parts().signature() != before[0]
    monkeypatch.setattr(PriceList, "revision", 2)
    assert PriceList().signature() != before[1]
