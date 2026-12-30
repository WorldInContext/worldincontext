import hashlib
import json
import re
from datetime import timedelta

import pytest
from allauth.account.models import EmailAddress
from django.apps import apps
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from django_rust_bridge.models import EmailLink

pytestmark = [pytest.mark.django_db, pytest.mark.urls("urls")]


@pytest.fixture
def ada():
    user = get_user_model().objects.create_user("ada")
    EmailAddress.objects.create(user=user, email="ada@example.org", verified=True)
    return user


@pytest.fixture
def ask(client, settings):
    def ask(kind, email, secret=settings.RUST_BRIDGE_EMAILS["SECRET"], client=client, **others):
        return client.post(
            "/internal/emails/",
            json.dumps({"kind": kind, "email": email, **others}),
            content_type="application/json",
            headers={"Authorization": f"Bearer {secret}"} if secret else {},
        ).status_code

    return ask


@pytest.fixture
def sent(monkeypatch):
    """The kind, the address and the token of each message."""
    messages = []
    monkeypatch.setattr("django_rust_bridge.tasks._send", lambda *message: messages.append(message))
    return messages


def test_only_the_api_can_ask(ask, sent, ada, admin_client, settings):
    for secret in [None, "", "wrong", "é"]:
        assert ask("sign_in", "ada@example.org", secret=secret) == 403
        assert ask("sign_in", "ada@example.org", secret=secret, client=admin_client) == 403
    settings.RUST_BRIDGE_EMAILS = {**settings.RUST_BRIDGE_EMAILS, "SECRET": ""}
    assert ask("sign_in", "ada@example.org", secret="") == 403
    del settings.RUST_BRIDGE_EMAILS
    assert ask("sign_in", "ada@example.org", secret="None") == 403
    assert not sent


def test_only_the_hash_of_a_link_is_kept(ask, sent, ada):
    assert ask("sign_in", "Ada@Example.org") == 202
    [(kind, email, token)] = sent
    assert (kind, email, len(token)) == ("sign_in", "ada@example.org", 43)
    link = EmailLink.objects.get()
    assert link.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert (link.kind, link.email, link.user, link.used_at) == (kind, email, None, None)
    assert link.expires_at - link.created_at == timedelta(minutes=15)


@pytest.mark.skipif(
    not apps.is_installed("django_pymissive"), reason="Pymissive does not support this database"
)
@pytest.mark.parametrize(
    ("provider", "debug", "kept"),
    [("fake.Fake", False, False), ("fake.Fake", True, True), ("scaleway.Scaleway", True, False)],
)
def test_pymissive_sends_the_link_and_forgets_it(
    ask, ada, settings, monkeypatch, provider, debug, kept
):
    from django_pymissive.models import Missive

    sent = []

    def send_email(self, **message):
        sent.append(message)
        return {"external_id": "id", "event": "sent"}

    monkeypatch.setattr(f"pymissive.providers.{provider}Provider.send_email", send_email)
    settings.PYMISSIVE_FORCE_PROVIDER = provider.split(".")[0]
    settings.DEBUG = debug
    assert ask("sign_in", "ada@example.org") == 202
    [message] = sent
    assert [recipient["email"] for recipient in message["recipients"]] == ["ada@example.org"]
    assert message["subject"] == "Votre lien de connexion à Stock"
    [token] = re.findall(r"http://localhost:8090/#sign_in=([\w-]{43})\s", message["body_text"])
    assert f'href="http://localhost:8090/#sign_in={token}"' in message["body_rich"]
    missive = Missive.objects.get()
    events = [str(event.__dict__) for event in missive.to_missiveevent.all()]
    assert (token in str(missive.__dict__)) == kept
    assert events and token not in "".join(events)


@pytest.mark.parametrize(
    ("kind", "email", "others", "expected"),
    [
        ("sign_in", "ada@example.org", {}, 1),
        ("sign_in", "new@example.org", {}, 0),
        ("sign_in", "new@example.org", {"sign_up": True}, 1),
        ("reset_password", "ada@example.org", {}, 1),
        ("reset_password", "new@example.org", {"sign_up": True}, 0),
        ("verify_email", "new@example.org", {"user_id": "ada"}, 1),
        ("verify_email", "ada@example.org", {"user_id": "ada"}, 0),
    ],
)
def test_a_link_is_sent_only_if_it_is_useful(ask, sent, ada, kind, email, others, expected):
    if "user_id" in others:
        others = {"user_id": str(ada.pk)}
    # The answer is the same, or it would tell who has an account.
    assert ask(kind, email, **others) == 202
    assert len(sent) == expected


def test_a_disabled_account_or_an_unverified_address_receives_nothing(ask, sent, ada):
    EmailAddress.objects.create(user=ada, email="unverified@example.org")
    ask("sign_in", "unverified@example.org")
    get_user_model().objects.update(is_active=False)
    ask("sign_in", "ada@example.org", sign_up=True)
    ask("verify_email", "new@example.org", user_id=str(ada.pk))
    assert not sent


def test_a_mailbox_cannot_be_flooded(ask, sent, ada):
    for _ in range(5):
        assert ask("sign_in", "ada@example.org") == 202
    assert len(sent) == 3
    EmailLink.objects.update(expires_at=timezone.now())
    ask("sign_in", "ada@example.org")
    assert len(sent) == 4
    assert EmailLink.objects.count() == 1


@pytest.mark.parametrize(
    "body",
    [
        "",
        "[]",
        "{}",
        '{"kind": "other", "email": "ada@example.org"}',
        '{"kind": "sign_in", "email": "ada"}',
        '{"kind": "sign_in", "email": null}',
        '{"kind": "sign_in", "email": "ada@example.org", "user_id": "1"}',
        '{"kind": "verify_email", "email": "ada@example.org"}',
    ],
)
def test_a_malformed_request_is_refused(client, settings, body):
    headers = {"Authorization": f"Bearer {settings.RUST_BRIDGE_EMAILS['SECRET']}"}
    answer = client.post(
        "/internal/emails/", body, content_type="application/json", headers=headers
    )
    assert answer.status_code == 400
    assert client.get("/internal/emails/", headers=headers).status_code == 405


def test_admin_shows_links_without_their_hash(admin_client, ask, sent, ada):
    ask("sign_in", "ada@example.org")
    link = EmailLink.objects.get()
    assert (
        admin_client.get(reverse("admin:django_rust_bridge_emaillink_changelist")).status_code
        == 200
    )
    page = admin_client.get(reverse("admin:django_rust_bridge_emaillink_change", args=[link.pk]))
    assert page.status_code == 200 and link.token_hash not in page.text
