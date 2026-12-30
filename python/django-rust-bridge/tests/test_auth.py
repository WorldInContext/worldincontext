import json
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.urls import reverse
from django.utils import timezone

from django_rust_bridge.models import Preferences, Session

FIXTURES = Path(__file__).parents[3] / "contracts/django-rust-bridge/v1/passwords.json"


@pytest.mark.parametrize(
    "case", json.loads(FIXTURES.read_text("utf-8"))["cases"], ids=lambda case: case["name"]
)
def test_django_agrees_with_the_shared_cases(settings, case):
    settings.PASSWORD_HASHERS = [
        "django.contrib.auth.hashers.PBKDF2PasswordHasher",
        "django.contrib.auth.hashers.Argon2PasswordHasher",
    ]
    assert check_password(case["password"], case["encoded"]) is case["valid"]


@pytest.fixture
def session(admin_user):
    now = timezone.now()
    return Session.objects.create(
        user=admin_user,
        access_hash="a" * 64,
        access_expires_at=now,
        family_hash="f" * 64,
        refresh_hash="r" * 64,
        password_fingerprint="p" * 64,
        created_at=now,
        refreshed_at=now,
        expires_at=now + timedelta(days=1),
    )


def test_admin_shows_sessions_without_their_hashes_and_can_end_them(admin_client, session):
    url = reverse("admin:django_rust_bridge_session_changelist")
    assert admin_client.get(url).status_code == 200
    page = admin_client.get(reverse("admin:django_rust_bridge_session_change", args=[session.pk]))
    assert page.status_code == 200
    assert "a" * 64 not in page.text and "f" * 64 not in page.text
    assert admin_client.get(url + "add/").status_code == 403

    delete = reverse("admin:django_rust_bridge_session_delete", args=[session.pk])
    admin_client.post(delete, {"post": "yes"})
    assert not Session.objects.exists()


def test_deleting_an_account_ends_its_sessions(session):
    get_user_model().objects.all().delete()
    assert not Session.objects.exists()


def test_allauth_agrees_with_the_shared_codes(monkeypatch):
    from allauth.mfa.models import Authenticator
    from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
    from allauth.mfa.totp.internal.auth import validate_totp_code

    cases = json.loads(FIXTURES.with_name("second-factors.json").read_text("utf-8"))
    for case in cases["totp"]:
        monkeypatch.setattr("time.time", lambda now=case["time"]: now)
        assert validate_totp_code(case["secret"], case["code"])
    for case in cases["recovery_codes"]:
        stored = Authenticator(data={"seed": case["seed"], "used_mask": 1})
        assert RecoveryCodes(stored).generate_codes() == case["codes"]
        assert RecoveryCodes(stored).get_unused_codes() == case["codes"][1:]


def test_preferences_are_on_the_page_of_the_account_and_can_be_reset(admin_client, admin_user):
    url = reverse("admin:auth_user_change", args=[admin_user.pk])
    assert admin_client.get(url).status_code == 200  # an account without preferences
    preferences = Preferences.objects.create(
        user=admin_user, appearance={"theme": "sepia"}, updated_at=timezone.now()
    )
    page = admin_client.get(url)
    assert "sepia" in page.text
    # Seen, but not written: the API could be writing it at the same time.
    assert 'name="preferences-0-appearance"' not in page.text

    form = {
        "username": "admin",
        "is_active": "on",
        "is_staff": "on",
        "is_superuser": "on",
        "date_joined_0": "2026-01-01",
        "date_joined_1": "00:00:00",
        "preferences-TOTAL_FORMS": 1,
        "preferences-INITIAL_FORMS": 1,
        "preferences-0-id": preferences.pk,
        "preferences-0-user": admin_user.pk,
        "preferences-0-appearance": "{}",
    }
    assert admin_client.post(url, form).status_code == 302
    assert Preferences.objects.get().appearance == {"theme": "sepia"}
    assert admin_client.post(url, {**form, "preferences-0-DELETE": "on"}).status_code == 302
    assert not Preferences.objects.exists()
