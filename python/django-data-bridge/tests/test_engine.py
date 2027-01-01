import hashlib
import tempfile
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path

import pytest
from catalogue.models import Part, PriceSummary
from catalogue.pipelines import Parts, PartSink
from data_bridge import DownloadError
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.urls import reverse
from providerkit import Fallback, InvalidFile

from django_data_bridge import get_pipelines
from django_data_bridge.engine import create_run, execute, keep_file, latest_file, start
from django_data_bridge.models import Issue, PipelineState, RecordedFact, Run, Snapshot
from django_data_bridge.schedule import freshness

HEADER = "reference,price\n"
CATALOGUE = HEADER + "bolt,1.50\nnut,0.50\nscrew,2.00\n"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def supplier(monkeypatch):
    """A supplier whose catalogue the test can change."""
    content = {"text": CATALOGUE, "downloads": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            content["downloads"] += 1
            self.send_response(200 if content["text"] else 404)
            self.end_headers()
            self.wfile.write(content["text"].encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("DATA_BRIDGE_PARTS_URL", f"http://127.0.0.1:{server.server_port}/p.csv")
    yield content
    server.shutdown()
    server.server_close()


def run(**options):
    return execute(create_run("parts", **options))


def counts(run):
    assert run.status == "succeeded", run.error
    return run.created, run.updated, run.withdrawn, run.unchanged, run.set_aside


@pytest.mark.django_db
def test_only_what_changed_is_recorded(supplier):
    assert counts(run()) == (3, 0, 0, 0, 0)
    assert counts(run()) == (0, 0, 0, 3, 0)
    supplier["text"] = HEADER + "bolt,1.75\nnut,0.50\nwasher,0.10\n"
    changed = run(allow_withdrawals=True)
    assert counts(changed) == (1, 1, 1, 1, 0)
    assert str(Part.objects.get(reference="bolt").price) == "1.75"
    assert Part.objects.get(reference="screw").withdrawn
    assert set(RecordedFact.objects.values_list("key", flat=True)) == {"bolt", "nut", "washer"}
    assert RecordedFact.objects.get(key="bolt").run == changed


@pytest.mark.django_db
def test_thousands_of_facts_can_change_at_once(supplier):
    def rows(numbers, price):
        return HEADER + "".join(f"part{number},{price}\n" for number in numbers)

    supplier["text"] = rows(range(2500), 1)
    assert counts(run()) == (2500, 0, 0, 0, 0)
    supplier["text"] = rows(range(1200), 2)
    assert counts(run(allow_withdrawals=True)) == (0, 1200, 1300, 0, 0)
    assert counts(run()) == (0, 0, 0, 1200, 0)


@pytest.mark.django_db
def test_the_file_is_kept_with_its_license(supplier):
    snapshot = run().snapshot
    assert (snapshot.license, snapshot.version) == ("CC0", "1")
    assert snapshot.file.read().decode() == CATALOGUE
    assert run().snapshot == snapshot


@pytest.mark.django_db
def test_only_the_last_files_of_a_large_source_are_kept(supplier, monkeypatch):
    monkeypatch.setattr(Parts, "keep_files", 1)
    first = run().snapshot
    path = first.file.path
    supplier["text"] = CATALOGUE.replace("1.50", "1.75")
    second = run().snapshot
    first.refresh_from_db()
    assert not first.file and first.sha256 and not Path(path).exists()
    assert second.file.storage.exists(second.file.name)
    supplier["text"] = CATALOGUE  # The source goes back: its file is there again.
    assert run().snapshot == first
    assert [bool(one.file) for one in Snapshot.objects.order_by("pk")] == [True, False]


@pytest.mark.django_db
def test_a_file_with_a_known_checksum_is_downloaded_once(supplier, monkeypatch):
    monkeypatch.setenv("DATA_BRIDGE_PARTS_SHA256", run().snapshot.sha256)
    counts(run())
    assert supplier["downloads"] == 1
    kept = Snapshot.objects.get()
    kept.file.storage.delete(kept.file.name)
    counts(run())
    assert supplier["downloads"] == 2


@pytest.mark.django_db
def test_facts_set_aside_do_not_stop_the_others_nor_erase_the_past(supplier, monkeypatch):
    monkeypatch.setattr(Parts, "max_set_aside_share", 1)
    run()
    supplier["text"] = HEADER + "bolt,-1\nnut,\nscrew,3\nnail,-1\n"
    second = run()
    assert counts(second) == (0, 1, 0, 0, 3)
    reasons = dict(Issue.objects.filter(run=second).values_list("key", "reason"))
    assert reasons == {"bolt": "Negative price.", "nut": "No price.", "nail": "Negative price."}
    assert str(Part.objects.get(reference="bolt").price) == "1.50"
    assert not Part.objects.filter(withdrawn=True).exists()
    # Once the source is repaired, the fact is recorded.
    supplier["text"] = HEADER + "bolt,4\nnut,0.50\nscrew,3\n"
    assert counts(run()) == (0, 1, 0, 2, 0)


@pytest.mark.django_db
def test_a_source_that_lost_its_content_changes_nothing(supplier):
    run()
    supplier["text"] = HEADER + "bolt,1.50\n"
    refused = run()
    assert refused.status == "failed"
    assert "2 of the 3 facts" in refused.error
    assert not Part.objects.filter(withdrawn=True).exists()
    assert counts(run(allow_withdrawals=True)) == (0, 0, 2, 1, 0)


@pytest.mark.django_db
def test_a_source_that_makes_no_sense_changes_nothing(supplier):
    run()
    supplier["text"] = HEADER + "bolt,9\nnut,\nscrew,\n"
    refused = run()
    assert "2 facts cannot be used, out of 3. nut: No price." in refused.error
    assert str(Part.objects.get(reference="bolt").price) == "1.50"


@pytest.mark.django_db
def test_a_failure_leaves_the_last_valid_data(supplier, monkeypatch):
    run()
    supplier["text"] = ""
    failed = run()
    assert failed.status == "failed"
    assert "404" in failed.error
    assert failed.finished_at

    supplier["text"] = HEADER + "bolt,9\nnut,0.50\nscrew,2.00\n"
    apply = PartSink.apply

    def crash(self, changes, targets):
        apply(self, changes, targets)
        raise RuntimeError("disk full")

    monkeypatch.setattr(PartSink, "apply", crash)
    assert "disk full" in run().error
    assert str(Part.objects.get(reference="bolt").price) == "1.50"


@pytest.mark.django_db
def test_a_run_is_executed_once(supplier):
    first = run()
    assert execute(first).created == 3
    assert supplier["downloads"] == 1


@pytest.mark.django_db
def test_an_interruption_is_recorded(supplier, monkeypatch):
    def stop(self, path):
        raise KeyboardInterrupt

    monkeypatch.setattr("catalogue.pipelines.PartsProvider.read", stop)
    with pytest.raises(KeyboardInterrupt):
        run()
    assert Run.objects.get().status == "failed"


@pytest.mark.django_db(transaction=True)
def test_the_task_runs_what_follows(supplier):
    start("parts")
    assert list(Run.objects.order_by("id").values_list("pipeline__code", "status")) == [
        ("parts", "succeeded"),
        ("price-list", "succeeded"),
    ]
    assert str(PriceSummary.objects.get().highest) == "2.00"
    supplier["text"] = ""
    start("parts")
    assert list(Run.objects.values_list("status", flat=True)[:2]) == ["skipped", "failed"]


@pytest.mark.django_db
def test_the_command(supplier):
    out = StringIO()
    call_command("run_pipeline", stdout=out)
    assert "parts: Parts of the supplier" in out.getvalue()
    call_command("run_pipeline", "parts", "price-list", stdout=out)
    assert "parts: 3 created, 0 updated" in out.getvalue()
    assert Run.objects.count() == 2
    with pytest.raises(CommandError, match="Unknown pipelines: x"):
        call_command("run_pipeline", "x")
    supplier["text"] = ""
    with pytest.raises(CommandError, match="404"):
        call_command("run_pipeline", "parts", stdout=out)
    call_command("run_pipeline", "parts", "--enqueue", stdout=out)
    assert Run.objects.first().status == "queued"


def url(name, *args):
    return reverse(f"admin:django_data_bridge_{name}", args=args)


@pytest.mark.django_db(transaction=True)
def test_the_admin_runs_a_pipeline(admin_client, supplier, monkeypatch):
    monkeypatch.setattr(Parts, "max_set_aside_share", 1)
    state = PipelineState.objects.get_or_create(code="parts", defaults={"name": "Parts"})[0]
    page = url("pipelinestate_run_view", state.pk)
    asked = admin_client.get(page)
    assert "in the background" in asked.text
    assert not Run.objects.exists()
    response = admin_client.post(page, {"action": "confirm"})
    assert response.status_code == 302, response.text
    assert Run.objects.last().status == "succeeded"
    assert Run.objects.last().created_by
    supplier["text"] = HEADER + "bolt,\n"
    assert admin_client.post(page, {"action": "confirm"}).status_code == 302
    assert Run.objects.filter(status="failed").count() == 1
    forced = url("pipelinestate_run_allowing_withdrawals_view", state.pk)
    assert admin_client.post(forced, {"action": "confirm"}).status_code == 302
    run = Run.objects.filter(pipeline=state).first()
    assert (run.status, run.withdrawn, run.set_aside) == ("succeeded", 2, 1)
    action = {"action": "run_selected", "_selected_action": [state.pk]}
    admin_client.post(url("pipelinestate_changelist"), action)
    assert Run.objects.filter(pipeline=state).count() == 4
    for page in (
        url("pipelinestate_changelist"),
        url("pipelinestate_change", state.pk),
        url("run_changelist") + f"?pipeline__id__exact={state.pk}",
        url("run_change", run.pk),
        url("issue_changelist") + f"?run__id__exact={run.pk}",
        url("snapshot_changelist"),
    ):
        assert admin_client.get(page).status_code == 200, page
    assert "bolt" in admin_client.get(url("issue_changelist") + f"?run__id__exact={run.pk}").text


@pytest.mark.django_db
def test_running_needs_its_own_permission(client):
    state = PipelineState.objects.get_or_create(code="parts", defaults={"name": "Parts"})[0]
    user = get_user_model().objects.create_user("reader", password="x", is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="view_pipelinestate"))
    client.force_login(user)
    assert "run-view" not in client.get(url("pipelinestate_change", state.pk)).text
    for name in ("run_view", "run_allowing_withdrawals_view", "add_copy_view"):
        page = url(f"pipelinestate_{name}", state.pk)
        assert client.post(page, {"action": "confirm"}).status_code == 403
    assert not Run.objects.exists()


@pytest.mark.django_db
def test_migrate_lists_the_pipelines():
    call_command("migrate", verbosity=0)
    assert set(PipelineState.objects.values_list("code", flat=True)) == {"parts", "price-list"}


def test_mistakes_in_the_settings_are_reported():
    from django_data_bridge.checks import check_pipelines

    assert check_pipelines(None) == []
    with override_settings(DATA_BRIDGE_PIPELINES=["catalogue.pipelines.Parts"]):
        assert [error.id for error in check_pipelines(None)] == ["data_bridge.E002"]
    with override_settings(DATA_BRIDGE_PIPELINES=["catalogue.nothing.Parts"]):
        assert [error.id for error in check_pipelines(None)] == ["data_bridge.E001"]
    with override_settings(DATA_BRIDGE_PIPELINES=["catalogue.pipelines.Parts"] * 2):
        with pytest.raises(ValueError, match="Two pipelines"):
            get_pipelines()


def test_a_pattern_finds_the_pipelines_of_every_package(tmp_path, monkeypatch):
    files = {
        "shop/__init__.py": "",
        "shop/pipelines.py": "raise ImportError('Not in a package: never read.')",
        "shop/empty/__init__.py": "",
        "shop/stock/__init__.py": "",
        "shop/stock/pipelines.py": "from catalogue.pipelines import Parts, PriceList",
        "shop/sales/__init__.py": "",
        "shop/sales/pipelines.py": "from django_data_bridge import Pipeline\n"
        "class Base(Pipeline): pass\n"
        "class Sales(Base): code = name = 'sales'\n",
        "shop/sales/online/__init__.py": "",
        "shop/sales/online/pipelines.py": "from django_data_bridge import Pipeline\n"
        "class Online(Pipeline): code = name = 'online'\n",
    }
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(content)
    monkeypatch.syspath_prepend(tmp_path)
    with override_settings(DATA_BRIDGE_PIPELINES=["shop.*.pipelines"]):
        assert set(get_pipelines()) == {"parts", "price-list", "sales"}
    with override_settings(DATA_BRIDGE_PIPELINES=["shop.**.pipelines"]):
        assert set(get_pipelines()) == {"parts", "price-list", "sales", "online"}
    # Those found twice keep their first place.
    with override_settings(DATA_BRIDGE_PIPELINES=["shop.sales.*.pipelines", "shop.**.pipelines"]):
        assert list(get_pipelines())[0] == "online"
        assert len(get_pipelines()) == 4
    with override_settings(DATA_BRIDGE_PIPELINES=["shop.*"]):
        with pytest.raises(ValueError, match="must look like"):
            get_pipelines()


def test_every_model_is_audited_except_the_facts():
    from django.apps import apps
    from django_boosted.models import AuditMixin

    models = apps.get_app_config("django_data_bridge").get_models()
    # There are millions of facts, and their run is audited.
    assert [model for model in models if not issubclass(model, AuditMixin)] == [RecordedFact]


def described():
    pipeline = Parts()
    pipeline.code, pipeline.name = "described", "Described in the database"
    return [pipeline, Parts()]


@override_settings(DATA_BRIDGE_PIPELINE_SOURCES=[f"{__name__}.described"])
def test_pipelines_can_come_from_a_function(caplog):
    # The one that takes a known code is ignored, and the project still works.
    assert list(get_pipelines()) == ["parts", "price-list", "described"]
    assert "Pipeline parts" in caplog.text


def deposit(client, text, day="2026-12-01"):
    state = PipelineState.objects.get_or_create(code="parts", defaults={"name": "Parts"})[0]
    file = SimpleUploadedFile("mine.csv", text.encode())
    page = url("pipelinestate_add_copy_view", state.pk)
    asked = client.get(page).text
    assert "exactly as Fictional supplier gives it" in asked
    assert 'enctype="multipart/form-data"' in asked
    return client.post(page, {"file": file, "copied_on": day})


@pytest.mark.django_db(transaction=True)
def test_a_copy_added_by_hand_replaces_a_source_that_does_not_answer(admin_client, supplier):
    supplier["text"] = ""
    assert run().status == "failed"
    assert deposit(admin_client, CATALOGUE).status_code == 302
    copied = Run.objects.filter(pipeline__code="parts").first()
    assert (copied.status, copied.created) == ("succeeded", 3)
    assert "404" in copied.source_error
    state = PipelineState.objects.with_activity().get(code="parts")
    assert state.copied_on == copied.snapshot.copied_on == date(2026, 12, 1)
    now = freshness(state, Parts())
    assert now.level == "copy"
    assert now.next_refresh == state.published_at + timedelta(days=1)
    page = admin_client.get(url("pipelinestate_changelist")).text
    assert "The source could not be reached: Parts" in page
    assert admin_client.get(url("run_changelist")).status_code == 200
    assert not admin_client.get(url("snapshot_change", copied.snapshot.pk)).context[
        "has_delete_permission"
    ]
    kept = admin_client.get(url("snapshot_download_view", copied.snapshot.pk))
    assert b"".join(kept.streaming_content).decode() == CATALOGUE

    # Still nothing: the copy stays, and this is not a failure.
    again = run()
    assert counts(again) == (0, 0, 0, 3, 0)
    assert again.source_error
    # An older copy is not used, a more recent one is.
    deposit(admin_client, CATALOGUE.replace("1.50", "1.10"), "2026-11-01")
    assert str(Part.objects.get(reference="bolt").price) == "1.50"
    deposit(admin_client, CATALOGUE.replace("1.50", "1.60"), "2026-12-02")
    assert str(Part.objects.get(reference="bolt").price) == "1.60"

    supplier["text"] = CATALOGUE.replace("1.50", "1.75")
    direct = run()
    assert counts(direct) == (0, 1, 0, 2, 0)
    assert not direct.source_error
    state.refresh_from_db()
    assert state.copied_on is None
    # What the source gave itself is more recent than the copies.
    supplier["text"] = ""
    assert run().status == "failed"
    assert str(Part.objects.get(reference="bolt").price) == "1.75"


@pytest.mark.django_db(transaction=True)
def test_a_copy_that_cannot_be_right_is_refused(admin_client, supplier, monkeypatch):
    assert "There is nothing in this file." in deposit(admin_client, HEADER).text
    late = deposit(admin_client, CATALOGUE, "2999-01-01").text
    assert "not come yet" in late and "exactly as Fictional supplier gives it" in late
    monkeypatch.setenv("DATA_BRIDGE_PARTS_SHA256", "0" * 64)
    assert "This is another file" in deposit(admin_client, CATALOGUE).text
    assert not Snapshot.objects.exists() and not supplier["downloads"]


@pytest.mark.django_db
def test_a_copy_of_another_edition_is_not_used(supplier, monkeypatch):
    first = run()
    PipelineState.objects.update(published_at=None)
    supplier["text"] = ""
    assert counts(run()) == (0, 0, 0, 3, 0)
    PipelineState.objects.update(published_at=None)
    Snapshot.objects.filter(pk=first.snapshot.pk).update(url="https://example.org/2025.csv")
    assert run().status == "failed"


def mirror(text, day):
    def find_fallback(self, service_name, dataset, path):
        assert service_name == "fetch" and not path.exists()
        if text is None:
            raise DownloadError("The mirror is down.")
        path.write_text(text)
        return Fallback(path, "mirror", day)

    return find_fallback


@pytest.mark.django_db(transaction=True)
def test_the_provider_can_have_its_own_fallback(admin_client, supplier, monkeypatch):
    supplier["text"] = ""
    provider = type(Parts.provider)
    monkeypatch.setattr(provider, "find_fallback", mirror(CATALOGUE, date(2026, 12, 1)))
    replaced = run()
    assert (replaced.status, replaced.created) == ("succeeded", 3)
    assert "404" in replaced.source_error
    assert PipelineState.objects.get(code="parts").copied_on == date(2026, 12, 1)
    # A copy added by hand is used if it is more recent, or if the mirror is down.
    deposit(admin_client, CATALOGUE.replace("1.50", "1.60"), "2026-12-02")
    assert str(Part.objects.get(reference="bolt").price) == "1.60"
    monkeypatch.setattr(provider, "find_fallback", mirror(None, None))
    assert counts(run()) == (0, 0, 0, 3, 0)
    recent = CATALOGUE.replace("1.50", "1.70")
    monkeypatch.setattr(provider, "find_fallback", mirror(recent, date(2026, 12, 3)))
    assert counts(run()) == (0, 1, 0, 2, 0)


@pytest.mark.django_db
def test_the_fallback_of_a_provider_must_be_the_expected_file(supplier, monkeypatch):
    supplier["text"] = ""
    provider = type(Parts.provider)
    monkeypatch.setattr(provider, "find_fallback", mirror(CATALOGUE, None))
    monkeypatch.setenv("DATA_BRIDGE_PARTS_SHA256", "0" * 64)
    assert run().status == "failed"
    assert not Snapshot.objects.exists()
    expected = hashlib.sha256(CATALOGUE.encode()).hexdigest()
    monkeypatch.setenv("DATA_BRIDGE_PARTS_SHA256", expected)
    assert run().status == "succeeded"


@pytest.mark.django_db
def test_a_copy_added_by_mistake_can_be_deleted(admin_client, supplier, tmp_path):
    path = tmp_path / "copy"
    path.write_text(CATALOGUE)
    provider = Parts.provider
    kept = keep_file(provider, provider.describe(), path, "0" * 64, copied_on=date(2026, 12, 1))
    file = Path(kept.file.path)
    assert file.exists()
    page = url("snapshot_delete", kept.pk)
    assert admin_client.post(page, {"post": "yes"}).status_code == 302
    assert not Snapshot.objects.exists() and not file.exists()


class ByTwo(Parts):
    code = "parts"
    record_by = 2


@pytest.mark.django_db
def test_a_long_import_keeps_what_it_recorded_before_it_stopped(supplier, monkeypatch):
    monkeypatch.setattr("django_data_bridge.engine.get_pipeline", lambda code: ByTwo())
    supplier["text"] = HEADER + "".join(f"part{i},{i}\n" for i in range(5)) + "bad,-1\n"
    calls, apply = [], PartSink.apply

    def stops(self, changes, targets):
        calls.append(sorted(changes.created | changes.updated))
        if len(calls) == 3:
            raise RuntimeError("stopped")
        return apply(self, changes, targets)

    monkeypatch.setattr(PartSink, "apply", stops)
    stopped = run()
    assert stopped.status == "failed"
    assert calls == [["part0", "part1"], ["part2", "part3"], ["bad", "part4"]]
    assert Part.objects.count() == RecordedFact.objects.count() == 4
    # Nothing says that the import is complete.
    assert PipelineState.objects.get(code="parts").published_at is None

    assert counts(run()) == (1, 0, 0, 4, 1)
    assert calls[3:] == [["bad", "part4"]]


@pytest.mark.django_db
def test_the_counts_are_those_of_all_the_steps(supplier, monkeypatch):
    monkeypatch.setattr("django_data_bridge.engine.get_pipeline", lambda code: ByTwo())
    supplier["text"] = HEADER + "bad,-1\n" + "".join(f"part{i},{i}\n" for i in range(6))
    done = run()
    assert counts(done) == (6, 0, 0, 0, 1)
    assert [issue.key for issue in Issue.objects.filter(run=done)] == ["bad"]
    text = "".join(f"part{i},{i + (i < 4)}\n" for i in range(1, 6))
    supplier["text"] = HEADER + text + "bad,-1\nlast,8\n"
    assert counts(run(allow_withdrawals=True)) == (1, 3, 1, 2, 1)
    assert Part.objects.get(reference="part0").withdrawn


PAGE = "<!DOCTYPE html><html><head><title>Site en maintenance</title></head></html>"


def keep(text, **options):
    """Keep a file without any check, as the former versions did."""
    provider = Parts.provider
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "file"
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        return keep_file(provider, provider.describe(), path, sha256, **options)


@pytest.mark.django_db
@pytest.mark.parametrize("address", ["p.csv", "export?day=1"])
def test_a_web_page_is_not_kept_and_a_copy_replaces_it(supplier, monkeypatch, address):
    url = Parts.provider.describe().url
    monkeypatch.setenv("DATA_BRIDGE_PARTS_URL", url.replace("p.csv", address))
    supplier["text"] = PAGE
    refused = run()
    assert (refused.status, refused.cause) == ("failed", "unavailable")
    assert "“Site en maintenance”" in refused.error
    assert not Snapshot.objects.exists()
    good = keep(CATALOGUE, copied_on=date(2026, 12, 1))
    replaced = run()
    assert counts(replaced) == (3, 0, 0, 0, 0)
    assert replaced.snapshot == good
    assert "“Site en maintenance”" in replaced.source_error


@pytest.mark.django_db
def test_the_wrong_files_kept_before_are_left_out(supplier, caplog):
    good = keep(CATALOGUE, copied_on=date(2026, 12, 1))
    for day, text in enumerate([PAGE, HEADER, b"reference,price\n\xff,1\n"], 2):
        keep(text, copied_on=date(2026, 12, day))
    assert latest_file(Parts.provider).day == date(2026, 12, 4)
    supplier["text"] = ""
    replaced = run()
    assert counts(replaced) == (3, 0, 0, 0, 0)
    assert replaced.snapshot == good
    assert caplog.text.count("is left out") == 3
    Snapshot.objects.filter(copied_on__gt=date(2026, 12, 2)).delete()
    assert latest_file(Parts.provider) == good


@pytest.mark.django_db
def test_a_file_that_cannot_be_read_is_replaced_by_a_copy(supplier, monkeypatch):
    read = type(Parts.provider).read

    def stops(self, path):
        for row in read(self, path):
            if row["reference"] == "broken":
                raise ValueError("cut")
            yield row

    monkeypatch.setattr(type(Parts.provider), "read", stops)
    supplier["text"] = CATALOGUE + "broken,1\n"
    failed = run()
    assert failed.error == "UnreadableFile: This file cannot be read: ValueError: cut"
    # It stays here, to find out why, but it never replaces the source.
    assert failed.snapshot.has_file
    supplier["text"] = ""
    assert "404" in run().error
    good = keep(CATALOGUE, copied_on=date(2026, 12, 1))
    assert run().snapshot == good
    # An import that already has more recent data keeps it.
    supplier["text"] = CATALOGUE
    assert not run().source_error
    supplier["text"] = CATALOGUE + "broken,2\n"
    assert run().status == "failed"


@pytest.mark.django_db
def test_a_provider_can_check_its_files_in_its_own_way(supplier, monkeypatch):
    def check(self, file, name=""):
        if b"bolt" not in file.read():
            raise InvalidFile("There is no bolt.")

    monkeypatch.setattr(type(Parts.provider), "check_source_file", check)
    supplier["text"] = HEADER + "nut,1\n"
    assert "There is no bolt." in run().error
    assert not Snapshot.objects.exists()
    supplier["text"] = CATALOGUE
    assert counts(run()) == (3, 0, 0, 0, 0)


@pytest.mark.django_db
def test_an_empty_file_is_refused_unless_it_may_be_empty(supplier, monkeypatch, tmp_path):
    monkeypatch.setattr(
        type(Parts.provider), "fetch", lambda self, dataset, path: path.write_text("") or "0" * 64
    )
    assert "The file is empty." in run().error
    monkeypatch.setattr(Parts, "may_be_empty", True)
    assert counts(run()) == (0, 0, 0, 0, 0)
