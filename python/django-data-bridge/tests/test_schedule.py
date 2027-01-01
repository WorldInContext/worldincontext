import hashlib
import threading
import time
from datetime import timedelta
from io import StringIO

import pytest
import requests
from catalogue.pipelines import Parts, PriceList
from data_bridge import DataProvider, DownloadError, Fact, SourceRefused, report
from django.core.management import CommandError, call_command
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from django_data_bridge import in_order
from django_data_bridge.ahead import Download, Downloads, _next_downloads, downloads, site_of
from django_data_bridge.checks import check_pipelines
from django_data_bridge.engine import create_batch, create_run, execute, next_run, start_everything
from django_data_bridge.models import Batch, PipelineState, RecordedFact, Run, RunProgress
from django_data_bridge.pipelines import Pipeline
from django_data_bridge.progress import get_progress
from django_data_bridge.schedule import due_pipelines, freshness, refresh, retry

pytestmark = pytest.mark.django_db(transaction=True)

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


class Empty:
    def apply(self, changes, targets):
        return {}, {}


def fake(name, **attributes):
    """A pipeline whose facts are in ``content``, or that fails if there are none."""

    def facts(self, records, dataset):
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
        for module in ("pipelines", "engine", "schedule", "admin", "checks", "ahead"):
            monkeypatch.setattr(f"django_data_bridge.{module}.get_pipelines", lambda: found)
        command = "django_data_bridge.management.commands.run_pipeline.get_pipelines"
        monkeypatch.setattr(command, lambda: found)
        PipelineState.objects.all().delete()
        for code in found:
            PipelineState.objects.create(code=code, name=code)

    return declare


def progress_url(batch):
    return reverse("admin:django_data_bridge_batch_progress_view", args=[batch.pk])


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
    assert response.url == progress_url(batch)
    shown = admin_client.get(response.url).text
    assert "3 of 3 imports done" in shown and "Finished." in shown and "closed is closed" in shown
    assert 'http-equiv="refresh"' not in shown
    assert batch.created_by
    assert "succeeded" in shown.lower()
    assert "3 of 3" in admin_client.get(reverse("admin:django_data_bridge_batch_changelist")).text

    shown = admin_client.get(listing).text
    assert "The last import failed: closed." in shown
    assert "There is no data yet" not in shown
    assert "up to date" in shown
    assert "every 7 days" in shown
    state = PipelineState.objects.get(code="map")
    change = reverse("admin:django_data_bridge_pipelinestate_change", args=[state.pk])
    values = {"refresh_days": "3", "is_enabled": "on", "name": "x"}
    assert admin_client.post(change, values).status_code == 302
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


def listing(admin_client):
    return admin_client.get(reverse("admin:django_data_bridge_pipelinestate_changelist")).text


def failing(name, error):
    def facts(self, records, dataset):
        raise error

    return fake(name, facts=facts)


def test_a_failure_says_whether_it_comes_from_the_source(declare, admin_client):
    late = DownloadError("late")
    late.__cause__ = requests.ConnectTimeout()
    declare(
        failing("guarded", SourceRefused("403")),
        failing("asleep", late),
        failing("broken", KeyError("price")),
    )
    start_everything()
    causes = dict(Run.objects.values_list("pipeline__code", "cause"))
    assert causes == {"guarded": "refused", "asleep": "unavailable", "broken": ""}
    shown = listing(admin_client)
    assert "The source refuses to answer us: guarded." in shown
    assert "The source is unavailable: asleep." in shown
    assert "The last import failed: broken." in shown
    assert "access refused" in shown


def test_a_source_without_its_key_is_not_asked(declare, admin_client, monkeypatch):
    monkeypatch.setattr(type(Parts.provider), "required_settings", ("PARTS_KEY",))
    monkeypatch.delenv("PARTS_KEY", raising=False)
    declare(Parts, PriceList)
    start_everything()
    run = Run.objects.get(pipeline__code="parts")
    assert (run.status, run.step) == ("skipped", "Not configured: set PARTS_KEY")
    assert "parts" not in due_pipelines()
    shown = listing(admin_client)
    assert "Not configured: parts. Set PARTS_KEY." in shown and "There is no data yet" not in shown
    monkeypatch.setenv("PARTS_KEY", "x")
    assert "parts" in due_pipelines()


def test_a_disabled_pipeline_never_runs(declare, admin_client):
    declare(fake("map", followed_by=("best",)), fake("best"), fake("slow", refresh_every=DAY))
    page = reverse("admin:django_data_bridge_pipelinestate_changelist")
    slow = PipelineState.objects.get(code="slow")
    action = {"action": "disable_selected", "_selected_action": [slow.pk]}
    admin_client.post(page, action)
    start_everything()
    assert [code for code, _ in runs()] == ["map", "best"]
    assert refresh(timezone.now() + 9 * DAY) is None
    assert level("slow", fake("slow")) == "disabled"
    refused = admin_client.post(page, action | {"action": "run_selected"}, follow=True)
    assert "Slow is disabled." in refused.text
    with pytest.raises(CommandError, match="Disabled"):
        call_command("run_pipeline", "slow", stdout=StringIO(), stderr=StringIO())
    # One that follows another is left out as well.
    PipelineState.objects.filter(code="best").update(is_enabled=False)
    call_command("run_pipeline", "map", stdout=StringIO())
    assert runs()[-2:] == [("map", "succeeded"), ("best", "skipped")]
    admin_client.post(page, action | {"action": "enable_selected"})
    assert "slow" in due_pipelines()


def test_a_success_without_any_fact_is_reported(declare, admin_client):
    def facts(self, records, dataset):
        return []

    declare(fake("hollow", facts=facts), fake("early", facts=facts, may_be_empty=True))
    start_everything()
    shown = listing(admin_client)
    assert "Loaded, but without any data: hollow." in shown
    assert level("early", fake("early", may_be_empty=True)) == "fresh"


def test_the_time_left_comes_from_the_last_times(declare, admin_client):
    declare(fake("map"), fake("best"), fake("slow"))
    batch = create_batch(["map", "best", "slow"])
    assert get_progress(batch).left is None
    now = timezone.now()
    before = Run.objects.create(
        pipeline=PipelineState.objects.get(code="slow"),
        status="succeeded",
        started_at=now - 5 * HOUR,
        finished_at=now - 3 * HOUR,
    )
    assert before.batch is None
    batch.runs.filter(pipeline__code="map").update(
        status="succeeded", started_at=now - HOUR, finished_at=now
    )
    running = batch.runs.get(pipeline__code="best")
    Run.objects.filter(pk=running.pk).update(status="running", started_at=now - HOUR / 2)
    # An hour like the others for "best", of which half is done, then two for "slow".
    progress = get_progress(batch)
    assert (progress.done, progress.total) == (1, 3)
    assert round(progress.left / HOUR, 1) == 2.5
    assert progress.text_left == "2 h 30"
    # What the run says of itself counts more, if it is longer.
    RunProgress.objects.create(run_id=running.pk, done=1, total=5, step_started_at=now - HOUR / 2)
    assert round(get_progress(batch).left / HOUR, 1) == 4
    shown = admin_client.get(progress_url(batch)).text
    assert "1 of 3 imports done" in shown and "1 of 5" in shown and "About 4 h left" in shown
    assert 'http-equiv="refresh"' in shown


@pytest.mark.skipif("connection.vendor == 'sqlite'", reason="One writer at a time")
def test_a_run_shows_its_progress_while_it_records(declare, monkeypatch):
    monkeypatch.setattr("django_data_bridge.progress._PERIOD", 0.05)
    seen = []

    class Slow:
        def apply(self, changes, targets):
            assert connection.in_atomic_block
            report(3, 10)
            for _ in range(100):
                time.sleep(0.05)
                if found := RunProgress.objects.values_list("done", "total").first():
                    seen.append(found)
                    break
            return {}, {}

    declare(fake("slow", get_sink=lambda self: Slow()))
    start_everything()
    assert runs() == [("slow", "succeeded")]
    assert seen == [(3, 10)]
    assert not RunProgress.objects.exists()


class Site(DataProvider):
    """A site whose files the test lets through, one name at a time."""

    abstract = True

    def __init__(self, name, host, log, error=None):
        self.name = self.display_name = name
        super().__init__()
        self.dataset_url = f"https://{host}/{name}"
        self.log, self.error = log, error

    def fetch(self, dataset, path, **query):
        self.log.append(f"get {self.name}")
        report(1, 2)
        if self.error:
            raise self.error
        path.write_text(self.name)
        return hashlib.sha256(self.name.encode()).hexdigest()

    def read(self, path):
        return [path.read_text()]


def site_import(name, host, log, wait=None, error=None, **attributes):
    class Sink:
        def apply(self, changes, targets):
            log.append(f"record {name}")
            for _ in range(200):
                if wait is None or wait(log):
                    break
                time.sleep(0.05)
            else:
                raise AssertionError(log)
            return {}, {}

    return fake(
        name,
        provider=Site(name, host, log, error),
        facts=lambda self, records, dataset: [Fact(one, one) for one in records],
        get_sink=lambda self: Sink(),
        **attributes,
    )


def in_the_order_of_records(log):
    return [line for line in log if line.startswith("record")]


def test_the_next_files_are_downloaded_while_an_import_is_recorded(declare, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DATA_BRIDGE_DOWNLOADS_AHEAD = 3
    log = []

    def others_are_there(log):
        return {"get b", "get c", "get closed"} <= set(log)

    declare(
        site_import("a", "one.org", log, wait=others_are_there),
        site_import("b", "two.org", log),
        site_import("c", "data.two.org", log),
        site_import("closed", "three.org", log, error=SourceRefused("403")),
        site_import("asks", "four.org", log, fetch=lambda self, dataset, path: ask(log, path)),
    )

    def ask(log, path):
        log.append("get asks")
        path.write_text("asks")
        return "0" * 64

    start_everything()
    assert [status for _code, status in runs()] == [*["succeeded"] * 3, "failed", "succeeded"]
    # The imports themselves keep their order, and each file is asked once.
    assert in_the_order_of_records(log) == ["record a", "record b", "record c", "record asks"]
    assert sorted(line for line in log if line.startswith("get")) == [
        "get a", "get asks", "get b", "get c", "get closed",
    ]  # fmt: skip
    # What an import asks for may depend on those before it.
    assert log.index("get asks") > log.index("record c")
    assert Run.objects.get(pipeline__code="closed").cause == "refused"
    assert not downloads.started and not downloads.waiting


def test_nothing_is_downloaded_ahead_for_an_import_that_may_be_useless(declare, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DATA_BRIDGE_DOWNLOADS_AHEAD = 3
    log = []
    declare(
        site_import("a", "one.org", log, followed_by=("follower",)),
        site_import("follower", "two.org", log),
        site_import("off", "three.org", log),
    )
    PipelineState.objects.filter(code="off").update(is_enabled=False)
    batch = create_batch(["a", "off"])
    assert [one.run_id for one in _next_downloads(batch.runs.earliest("pk"))] == []


def test_a_site_is_asked_for_one_file_at_a_time(declare):
    log = []
    first, second = (site_import(name, "a.one.org", log)() for name in "ab")
    ours = Downloads()
    with ours.asking(first):
        ours.waiting = [Download(1, second, site_of(second))]
        ours.threads = 1
        worker = threading.Thread(target=ours._work)
        worker.start()
        time.sleep(0.2)
        assert log == []
    worker.join(timeout=5)
    assert log == ["get b"]
    ours.started.pop(1).drop()


def retry_page():
    return reverse("admin:django_data_bridge_pipelinestate_retry_view")


def test_one_click_retries_only_what_gave_no_data(declare, admin_client, monkeypatch):
    monkeypatch.setattr(type(Parts.provider), "required_settings", ("PARTS_KEY",))
    monkeypatch.delenv("PARTS_KEY", raising=False)
    closed, hollow = [], []

    def facts(self, records, dataset):
        return [Fact("one", one) for one in hollow]

    declare(
        fake("map", followed_by=("best",)),
        fake("best"),
        fake("needy", needs=("closed",)),
        fake("closed", content=closed, followed_by=("total",)),
        fake("total"),
        fake("hollow", facts=facts),
        fake("early", facts=lambda *args: [], may_be_empty=True),
        fake("off", content=[]),
        fake("needs-off", needs=("off",)),
        Parts,
        PriceList,
        fake("needs-key", needs=("parts",)),
    )
    start_everything()
    PipelineState.objects.filter(code="off").update(is_enabled=False)
    before = Run.objects.count()
    assert retry_page() in listing(admin_client)
    shown = admin_client.get(retry_page()).text
    # The summary of the prices is empty as well, but only for want of the key.
    assert "Import again 3 pipelines" in shown
    assert "Failed: closed. Skipped: needy. Empty: hollow." in shown
    assert Run.objects.count() == before

    closed.append("1")
    hollow.append("1")
    response = admin_client.post(retry_page(), {"action": "confirm"})
    batch = Batch.objects.first()
    assert response.url == progress_url(batch)
    assert batch.reason == "retry"
    # "total" had succeeded without "closed", whose data is new.
    assert runs()[before:] == [
        ("closed", "succeeded"),
        ("hollow", "succeeded"),
        ("needy", "succeeded"),
        ("total", "succeeded"),
    ]
    again = admin_client.get(retry_page(), follow=True)
    assert "There is nothing to retry." in again.text


def test_a_failure_after_a_success_is_retried_without_useless_followers(declare):
    content = ["1"]
    declare(fake("map", content=content, followed_by=("best",)), fake("best"))
    start_everything()
    content.clear()
    execute(create_run("map"))
    content.append("1")
    retry()
    assert runs()[3:] == [("map", "succeeded"), ("best", "skipped")]
    assert retry() is None


def test_nothing_is_retried_while_imports_are_pending(declare, admin_client):
    declare(fake("closed", content=[]), fake("map"))
    start_everything()
    create_run("map")
    shown = admin_client.post(retry_page(), {"action": "confirm"}, follow=True).text
    assert "Imports are already in progress" in shown
    assert retry() is None
    assert Batch.objects.count() == 1


def test_a_retry_needs_the_permission_to_run(client, django_user_model):
    user = django_user_model.objects.create_user("reader", password="x", is_staff=True)
    client.force_login(user)
    assert client.post(retry_page(), {"action": "confirm"}).status_code == 403


def test_a_retry_brings_what_was_skipped_after_a_failure(declare):
    content = []
    declare(fake("map", content=content, followed_by=("best",)), fake("best"))
    call_command("run_pipeline", "map", "--enqueue", stdout=StringIO())
    assert runs() == [("map", "failed"), ("best", "skipped")]
    content.append("1")
    retry()
    assert runs()[2:] == [("map", "succeeded"), ("best", "succeeded")]
