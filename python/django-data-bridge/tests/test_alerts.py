from datetime import timedelta
from io import StringIO

import pytest
from catalogue.pipelines import Parts
from django.core.management import call_command
from django.utils import timezone
from test_schedule import declare, fake  # noqa: F401 - declare is a fixture

from django_data_bridge import alerts
from django_data_bridge.models import PipelineState, Run
from django_data_bridge.pipelines import Pipeline

pytestmark = pytest.mark.django_db(transaction=True)

DAY = timedelta(days=1)
NOW = timezone.now()
sent = []


def send(report):
    sent.append(report)


def refuse(report):
    raise OSError("closed")


@pytest.fixture(autouse=True)
def mailbox(settings, monkeypatch, declare):  # noqa: F811
    settings.DATA_BRIDGE_ALERTS = "test_alerts.send"
    sent.clear()

    def declare_all(*classes):
        found = {one.code: one() for one in classes}
        declare(*classes)
        monkeypatch.setattr(alerts, "get_pipelines", lambda: found)

    return declare_all


def add_run(code, day, status="failed", **values):
    """A run that finished on a day, 0 being today, with its effect on the pipeline."""
    when = NOW + day * DAY
    run = Run.objects.create(
        pipeline=PipelineState.objects.get(code=code),
        status=status,
        started_at=when,
        finished_at=when,
        **values,
    )
    Run.objects.filter(pk=run.pk).update(created_at=when)
    if status == "succeeded":
        copied_on = when.date() if values.get("source_error") else None
        PipelineState.objects.filter(code=code).update(
            published_at=when, copied_on=copied_on, signature=_signatures[code]
        )


_signatures: dict[str, str] = {}


def source(code, **values):
    one = fake(code, **{"refresh_every": DAY} | values)
    _signatures[code] = one().signature()
    return one


def check(day=0.0):
    """What the message of a day says, or None if there is none."""
    report = alerts.send_alerts(NOW + day * DAY)
    if report is None:
        return None
    assert sent.pop() is report and not sent
    problems = [(one.state.code, str(one.level), one.is_new) for one in report.problems]
    return problems, [state.code for state in report.recovered]


def test_a_source_that_fails_for_days_is_reported_once_then_every_week(mailbox):
    mailbox(source("map"))
    add_run("map", -5, "succeeded")
    for day in (-4, -3, -2):
        add_run("map", day, error="closed")
    assert check() is None  # It has only been failing for two days.
    add_run("map", -1, error="GET https://example.org/?key=secret: 503\nclosed")
    report = alerts.send_alerts(NOW)
    [problem] = report.problems
    assert (problem.level, problem.since, problem.is_new) == ("failing", NOW - 4 * DAY, True)
    assert problem.reason == "GET https://example.org/?… 503 closed"
    sent.clear()
    add_run("map", 6)
    assert check(6) is None
    assert check(7.1) == ([("map", "failing", False)], [])
    add_run("map", 7.2, "succeeded")
    assert check(7.3) is None  # One message a day at most.
    assert check(8.2) == ([], ["map"])
    assert check(9) is None


def test_one_failure_is_not_several_days_of_failures(mailbox):
    """Such as on a computer that was off since then."""
    mailbox(source("map"))
    add_run("map", -10, "succeeded")
    add_run("map", -9)
    assert check() is None


def test_a_copy_is_reported_although_the_import_succeeds(mailbox):
    mailbox(source("map"))
    add_run("map", -6, "succeeded")
    add_run("map", -5)
    for day in (-4, -1):
        add_run("map", day, "succeeded", source_error="no answer")
    report = alerts.send_alerts(NOW)
    [problem] = report.problems
    assert (problem.level, problem.since) == ("copy", NOW - 5 * DAY)
    assert problem.reason == "no answer"


def test_a_stopped_worker_is_reported(mailbox):
    mailbox(source("map"), source("fixed", refresh_every=None))
    add_run("map", -5, "succeeded")
    add_run("fixed", -5, "succeeded")
    assert check(-1.5) is None
    assert check() == ([("map", "late", True)], [])


def test_a_worker_that_catches_up_is_left_alone(mailbox):
    mailbox(source("map"), source("other"))
    add_run("map", -9, "succeeded")
    add_run("other", -0.1, "succeeded")
    assert check() is None


def test_what_nobody_expects_is_not_reported(mailbox, monkeypatch):
    monkeypatch.setattr(type(Parts.provider), "required_settings", ("PARTS_KEY",))
    monkeypatch.delenv("PARTS_KEY", raising=False)
    sources = [source(code) for code in ("off", "stopped", "trial", "known")]
    mailbox(*sources, source("silent", alert_after=None), Parts)
    for code in ("off", "stopped", "silent", "known", "parts"):
        _signatures.setdefault(code, "")
        add_run(code, -9, "succeeded")
    for day in (-8, -1):
        for code in ("off", "stopped", "trial", "silent", "known", "parts"):
            add_run(code, day)
    PipelineState.objects.filter(code="off").update(is_enabled=False)
    PipelineState.objects.filter(code="stopped").update(refresh_days=0)
    assert check() == ([("known", "failing", True)], [])
    # Turned off after a message, it has not recovered.
    PipelineState.objects.filter(code="known").update(is_enabled=False)
    assert check(2) is None
    assert not PipelineState.objects.exclude(alerted_at=None).exists()


def test_each_pipeline_can_have_its_own_patience(mailbox):
    mailbox(source("slow", alert_after=10 * DAY), source("quick", alert_after=DAY))
    for code in ("slow", "quick"):
        add_run(code, -5, "succeeded")
        add_run(code, -4)
        add_run(code, -2)
    assert check() == ([("quick", "failing", True)], [])
    assert Pipeline.alert_after == 3 * DAY


def test_a_message_that_did_not_leave_is_sent_later(mailbox, settings):
    mailbox(source("map", content=[]))
    for day in (-9, -8, -1):
        add_run("map", day, "succeeded" if day == -9 else "failed")
    settings.DATA_BRIDGE_ALERTS = "test_alerts.refuse"
    call_command("refresh_pipelines", stdout=StringIO())  # It goes on without it.
    assert not PipelineState.objects.exclude(alerted_at=None).exists()
    settings.DATA_BRIDGE_ALERTS = None
    assert check() is None
    settings.DATA_BRIDGE_ALERTS = "test_alerts.send"
    assert check() == ([("map", "failing", True)], [])
