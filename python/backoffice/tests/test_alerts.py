from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from django_data_bridge import alerts
from django_data_bridge.models import PipelineState, Run
from django_pymissive.models import Missive

DAY = timedelta(days=1)


@pytest.fixture
def broken(db):
    """Two sources whose site has been closed for a week: one of them has a copy."""
    now = timezone.now()
    for code, status in (("natural-earth", "failed"), ("insee-population", "succeeded")):
        state, _ = PipelineState.objects.get_or_create(code=code, defaults={"name": code})
        for days in (20, 7, 1):
            when = now - days * DAY
            is_closed = days < 20
            Run.objects.create(
                pipeline=state,
                status=status if is_closed else "succeeded",
                source_error="closed {% now %} {{ x }}" if is_closed else "",
                error="L'accès est fermé {{% if" if is_closed and status == "failed" else "",
                cause="unavailable" if is_closed and status == "failed" else "",
                finished_at=when,
            )
        good = now - (20 if status == "failed" else 1) * DAY
        copied_on = None if status == "failed" else (now - 30 * DAY).date()
        PipelineState.objects.filter(pk=state.pk).update(published_at=good, copied_on=copied_on)


def test_the_message_says_what_is_broken(broken, settings):
    settings.ALERT_EMAILS = ["ada@example.org", "bob@example.org"]
    assert alerts.send_alerts()
    messages = {one.first_recipient.email: one for one in Missive.objects.all()}
    assert sorted(messages) == settings.ALERT_EMAILS
    assert all(one.external_id for one in messages.values())
    ada = messages["ada@example.org"]
    assert ada.subject == "WorldInContext : 2 sources à vérifier"
    text = ada.body_text
    assert "le site ne répond pas" in text and "L'accès est fermé { { % if" in text
    assert "copie du" in text and "closed { % now %} { { x }}" in text
    assert alerts.send_alerts() is None
    Run.objects.all().delete()
    PipelineState.objects.update(published_at=timezone.now(), copied_on=None)
    assert alerts.send_alerts(timezone.now() + 1.1 * DAY).recovered
    last = Missive.objects.exclude(pk__in=[one.pk for one in messages.values()]).first()
    assert last.subject == "WorldInContext : les sources remarchent"
    assert "Ces sources remarchent :" in last.body_text


def test_the_superusers_are_told_by_default(broken):
    users = get_user_model().objects
    users.all().delete()
    with pytest.raises(RuntimeError, match="ALERT_EMAIL"):
        alerts.send_alerts()
    users.create_superuser("chief", "chief@example.org", "x")
    users.create_user("reader", "reader@example.org", "x")
    assert alerts.send_alerts()
    [missive] = Missive.objects.all()
    assert missive.first_recipient.email == "chief@example.org"
