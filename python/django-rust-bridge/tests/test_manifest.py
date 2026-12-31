import json
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.core.management import CommandError, call_command
from django.db import connection

from django_rust_bridge.manifest import ManifestError, build_manifest

CATALOG = Path(__file__).parents[1] / "example" / "catalog" / "catalog.toml"
# MySQL asks its server for the type of a column.
pytestmark = pytest.mark.django_db


def write(path, reads):
    path.write_text(f"catalog_version = 1\n[[query]]\n[query.reads]\n{reads}\n")
    return path


def test_only_what_the_queries_read_is_in_the_manifest():
    manifest = build_manifest(CATALOG)
    assert (manifest["manifest_version"], manifest["database"]) == (6, connection.vendor)
    part, supplier = manifest["tables"]["stock_part"], manifest["tables"]["stock_supplier"]
    assert part["model"] == "stock.Part"
    assert set(part["columns"]) == {"id", "code", "quantity", "supplier_id"}
    assert part["columns"]["code"] == {"type": "varchar(20)", "null": False}
    assert part["columns"]["quantity"]["null"] is True
    assert {"id", "name"} <= set(supplier["columns"])
    if connection.vendor == "postgresql":  # elsewhere, Django groups by every column
        assert "phone" not in supplier["columns"]  # the private phone number


def test_signing_in_is_described_apart():
    manifest = build_manifest(CATALOG)
    auth = manifest["auth"]
    assert auth["user_columns"] == {
        "id": "id",
        "username": "username",
        "password": "password",
        "is_active": "is_active",
    }
    assert set(auth["tables"]["auth_user"]["columns"]) == set(auth["user_columns"].values())
    written = {auth["session_table"], auth["email_link_table"], auth["preferences_table"]}
    assert written < auth["tables"].keys()
    assert not auth["tables"].keys() & manifest["tables"].keys()


def test_allauth_is_described_with_what_signing_in_needs():
    auth = build_manifest(CATALOG)["auth"]
    assert auth["social"] == {
        "app_table": "socialaccount_socialapp",
        "account_table": "socialaccount_socialaccount",
        "email_table": "account_emailaddress",
    }
    assert "secret" in auth["tables"]["socialaccount_socialapp"]["columns"]
    factor = auth["second_factor"]
    assert "data" in auth["tables"][factor["authenticator_table"]]["columns"]
    assert "token_hash" in auth["tables"][factor["challenge_table"]]["columns"]
    assert factor["codes"] == {
        "issuer": "",
        "digits": 6,
        "period": 30,
        "recovery_digits": 8,
        "recovery_count": 10,
    }
    # Not the profile given by the provider.
    assert "extra_data" not in auth["tables"]["socialaccount_socialaccount"]["columns"]


def test_allauth_is_optional(settings):
    settings.INSTALLED_APPS = [
        name for name in settings.INSTALLED_APPS if not name.startswith("allauth")
    ]
    auth = build_manifest(CATALOG)["auth"]
    assert auth["social"] is None and auth["second_factor"] is None
    assert set(auth["tables"]) == {
        "auth_user",
        "django_rust_bridge_session",
        "django_rust_bridge_emaillink",
        "django_rust_bridge_preferences",
    }


def test_the_api_creates_accounts_as_django_does(settings):
    auth = build_manifest(CATALOG)["auth"]
    assert auth["password_iterations"] == PBKDF2PasswordHasher.iterations
    assert auth["sign_up"] == {
        "email": "email",
        "defaults": {
            "is_superuser": False,
            "is_staff": False,
            "is_active": True,
            "first_name": "",
            "last_name": "",
            "date_joined": {"now": True},
        },
    }
    # The API cannot write the other formats.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
    assert build_manifest(CATALOG)["auth"]["password_iterations"] is None


def test_an_account_that_needs_an_answer_is_left_to_django(monkeypatch):
    monkeypatch.setattr(get_user_model()._meta.get_field("last_name"), "blank", False)
    assert build_manifest(CATALOG)["auth"]["sign_up"] is None


def test_social_applications_of_several_sites_are_refused(settings, monkeypatch):
    # The administration would keep the pages of the sites after this test.
    monkeypatch.setattr("django.contrib.admin.autodiscover", lambda: None)
    settings.INSTALLED_APPS = [*settings.INSTALLED_APPS, "django.contrib.sites"]
    with pytest.raises(ManifestError, match="django.contrib.sites"):
        build_manifest(CATALOG)


def test_reads_of_several_queries_are_merged(tmp_path):
    path = write(tmp_path / "catalog.toml", 'stock_part = ["id"]')
    path.write_text(path.read_text() + '[[query]]\n[query.reads]\nstock_part = ["code"]\n')
    assert set(build_manifest(path)["tables"]["stock_part"]["columns"]) == {"id", "code"}


def test_every_unknown_table_and_column_is_reported(tmp_path):
    path = write(tmp_path / "catalog.toml", 'stock_part = ["id", "colour"]\nstock_box = ["id"]')
    with pytest.raises(ManifestError) as error:
        build_manifest(path)
    assert str(error.value) == "No model has the table stock_box.\nstock.Part has no column colour."


def test_command_writes_then_checks(tmp_path):
    path = write(tmp_path / "catalog.toml", 'stock_part = ["id"]')
    with pytest.raises(CommandError, match="not up to date"):
        call_command("export_manifest", path, check=True)
    call_command("export_manifest", path)
    written = json.loads((tmp_path / "manifest.json").read_text())
    assert written == build_manifest(path)
    call_command("export_manifest", path, check=True)
    write(path, 'stock_part = ["id", "code"]')
    with pytest.raises(CommandError, match="not up to date"):
        call_command("export_manifest", path, check=True)


def test_command_reports_a_broken_catalog(tmp_path):
    with pytest.raises(CommandError):
        call_command("export_manifest", tmp_path / "missing.toml")
    path = tmp_path / "catalog.toml"
    path.write_text("not toml")
    with pytest.raises(CommandError):
        call_command("export_manifest", path)


@pytest.mark.parametrize(
    ("name", "value"),
    [("MFA_SUPPORTED_TYPES", ["webauthn"]), ("MFA_RECOVERY_CODE_DIGITS", 20)],
)
def test_codes_that_the_api_cannot_check_are_left_to_django(settings, name, value):
    setattr(settings, name, value)
    assert build_manifest(CATALOG)["auth"]["second_factor"]["codes"] is None


def test_encrypted_secrets_are_left_to_django(settings, monkeypatch):
    from allauth.mfa.adapter import DefaultMFAAdapter

    class Encrypted(DefaultMFAAdapter):
        def decrypt(self, encrypted_text):
            return encrypted_text[::-1]

    monkeypatch.setattr("allauth.mfa.adapter.get_adapter", Encrypted)
    assert build_manifest(CATALOG)["auth"]["second_factor"]["codes"] is None
