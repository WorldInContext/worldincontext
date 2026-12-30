import smtplib

import pytest
from django_pymissive.models import Missive
from django_pymissive.shortcuts import send_email

pytestmark = pytest.mark.django_db


class FakeServer:
    """What smtplib would do, without a network."""

    def __init__(self, *address, **options):
        self.calls = [("connect", *address)]
        self.messages = []
        self.refused = {}
        FakeServer.last = self

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.calls.append(("quit",))

    def close(self):
        self.calls.append(("close",))

    def starttls(self, context):
        assert context.check_hostname
        self.calls.append(("starttls",))

    def login(self, *credentials):
        self.calls.append(("login", *credentials))

    def send_message(self, message):
        self.messages.append(message)
        return self.refused


@pytest.fixture(autouse=True)
def server(monkeypatch, settings):
    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    settings.PYMISSIVE_DEFAULT_PROVIDER = "smtp"
    FakeServer.last = None


def send(**others):
    missive = send_email(
        **{
            "name": "Ada",
            "email": "ada@example.org",
            "subject": "Votre lien à ouvrir",
            "body_text": "Bonjour\n",
            "body_rich": "<p>Bonjour</p>",
            **others,
        }
    )
    return Missive.objects.get(pk=missive.pk)


def test_pymissive_can_use_an_smtp_server(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "mail")
    missive = send()
    assert FakeServer.last.calls == [("connect", "mail", 25), ("quit",)]
    [message] = FakeServer.last.messages
    assert missive.external_id == message["Message-ID"]
    assert message["Message-ID"].endswith("@example.org>")
    assert message["To"] == "Ada <ada@example.org>"
    assert message["From"] == "WorldInContext <worldincontext@example.org>"
    assert message["Subject"] == "Votre lien à ouvrir"
    assert message.get_body(["plain"]).get_content() == "Bonjour\n"
    assert message.get_body(["html"]).get_content() == "<p>Bonjour</p>\n"


def test_a_password_is_only_sent_encrypted(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "me")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    assert not send().external_id
    assert FakeServer.last is None
    monkeypatch.setenv("SMTP_SECURITY", "starttls")
    monkeypatch.setenv("SMTP_PORT", "587")
    assert send().external_id
    assert FakeServer.last.calls == [
        ("connect", "localhost", 587),
        ("starttls",),
        ("login", "me", "secret"),
        ("quit",),
    ]


def test_a_failure_is_visible_in_the_admin(monkeypatch):
    def refuse(self, message):
        raise smtplib.SMTPServerDisconnected("closed")

    monkeypatch.setattr(FakeServer, "send_message", refuse)
    missive = send()
    assert (missive.status, missive.external_id) == ("error", None)
    assert "closed" in missive.last_send_error()


def test_a_header_cannot_be_added(monkeypatch):
    assert not send(subject="Hello\nBcc: eve@example.org").external_id
