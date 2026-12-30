"""The entrance of the admin: limited attempts, and the code of the second factor."""

import pytest
from allauth.mfa.models import Authenticator
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from allauth.mfa.totp.internal.auth import format_hotp_value, hotp_value
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

pytestmark = pytest.mark.django_db

SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
NOW = 1_800_000_000
INDEX = "/admin/"


@pytest.fixture(autouse=True)
def clock(monkeypatch, settings):
    """Codes that do not change during a test, and limits whose end can be reached."""
    now = [NOW]

    def tick():
        now[0] += 0.0001  # allauth tells the attempts apart by their time
        return now[0]

    monkeypatch.setattr("time.time", tick)
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast
    return now


@pytest.fixture
def ada():
    return get_user_model().objects.create_superuser("ada", password="right")


@pytest.fixture
def second_factor(ada):
    # As the API writes it.
    data = {"secret": SECRET, "last_counter": 1}
    Authenticator.objects.create(user=ada, type="totp", data=data)
    return Authenticator.objects.create(
        user=ada, type="recovery_codes", data={"seed": "s" * 43, "used_mask": 0}
    )


def code(now=NOW):
    return format_hotp_value(hotp_value(SECRET, now // 30))


def sign_in(client, password="right", username="ada", address="192.0.2.1", **data):
    data = {"login": username, "password": password, **data}
    return client.post(reverse("account_login"), data, REMOTE_ADDR=address)


def send_code(client, code):
    return client.post(reverse("mfa_authenticate"), {"code": code}, REMOTE_ADDR="192.0.2.1")


def is_in(client):
    return client.get(INDEX).status_code == 200


def test_the_admin_opens_with_a_password(client, ada):
    page = client.get("/admin/auth/user/", follow=True)
    assert page.redirect_chain[-1][0].startswith(reverse("account_login"))
    assert "Too many" not in page.text and 'value="/admin/auth/user/"' in page.text
    answer = sign_in(client, next="/admin/auth/user/")
    assert (answer.status_code, answer.url) == (302, "/admin/auth/user/")
    assert is_in(client)
    client.post(reverse("admin:logout"))
    assert not is_in(client)


def test_the_form_of_django_is_closed(client, ada):
    answer = client.post(reverse("admin:login"), {"username": "ada", "password": "right"})
    assert answer.status_code == 302 and not is_in(client)


def test_nobody_is_sent_to_another_site(client, ada):
    assert sign_in(client, next="https://example.org/").url == INDEX


def test_only_the_staff_enters(client, ada):
    get_user_model().objects.create_user("bob", password="right")
    refused = sign_in(client, username="bob")
    wrong = sign_in(client, username="nobody")
    # Neither the account nor its right password is revealed.
    assert refused.context["form"].errors == wrong.context["form"].errors
    assert not is_in(client)
    # The right leaves at once, not at the next sign-in.
    sign_in(client)
    get_user_model().objects.update(is_staff=False)
    assert not is_in(client)


def test_passwords_cannot_be_tried_without_limit(client, ada, clock):
    for _ in range(5):
        assert "Too many" not in sign_in(client, "wrong").text
    assert "Too many" in sign_in(client).text
    assert "Too many" in sign_in(client, username="ADA").text
    assert not is_in(client)
    # Nobody can lock the owner out from elsewhere.
    elsewhere = Client()
    sign_in(elsewhere, address="192.0.2.2")
    assert is_in(elsewhere)

    clock[0] += 15 * 60 + 1
    sign_in(client)
    assert is_in(client)


def test_an_address_cannot_try_many_accounts(client, ada, clock):
    for number in range(50):
        clock[0] += 3  # slower than the limit on all the requests of an address
        assert "Too many" not in sign_in(client, username=f"user{number}").text
    assert "Too many" in sign_in(client).text


def test_a_success_does_not_hide_the_failures(client, ada):
    for _ in range(5):
        sign_in(client, "wrong")
        other = Client()
        sign_in(other)
    assert "Too many" in sign_in(client).text


def test_the_code_is_asked_after_the_password(client, second_factor):
    answer = sign_in(client, next="/admin/auth/user/")
    assert answer.url == reverse("mfa_authenticate")
    assert not is_in(client)
    assert client.get(answer.url).status_code == 200
    assert "Incorrect code" in send_code(client, "000000").text
    assert not is_in(client)
    assert send_code(client, code()).url == "/admin/auth/user/"
    assert is_in(client)
    # The same code does not open another session.
    other = Client()
    sign_in(other)
    send_code(other, code())
    assert not is_in(other)


def test_a_recovery_code_works_once(client, second_factor):
    recovery = RecoveryCodes(second_factor).generate_codes()[0]
    sign_in(client)
    send_code(client, recovery)
    assert is_in(client)
    second_factor.refresh_from_db()
    assert second_factor.data["used_mask"] == 1  # what the API reads

    other = Client()
    sign_in(other)
    send_code(other, recovery)
    assert not is_in(other)


def test_codes_cannot_be_tried_without_limit(client, second_factor):
    sign_in(client)
    for _ in range(5):
        assert "Too many" not in send_code(client, "000000").text
    # Signing in again, even from elsewhere, does not give more attempts.
    other = Client()
    sign_in(other, address="192.0.2.2")
    answer = other.post(reverse("mfa_authenticate"), {"code": code()}, REMOTE_ADDR="192.0.2.2")
    assert "Too many" in answer.text and not is_in(other)


def test_one_can_leave_the_page_of_the_code(client, second_factor):
    sign_in(client)
    client.post(reverse("account_logout"))
    assert 'name="password"' in client.get(reverse("account_login")).text


def test_activating_the_second_factor_ends_the_sessions_without_it(client, ada, request):
    sign_in(client)
    assert is_in(client)
    request.getfixturevalue("second_factor")
    assert not is_in(client)
    sign_in(client)
    send_code(client, code())
    assert is_in(client)


def test_nothing_else_of_allauth_is_served(client):
    for page in ("signup/", "password/reset/", "email/", "2fa/", "google/login/"):
        assert client.get(f"/accounts/{page}").status_code == 404, page
