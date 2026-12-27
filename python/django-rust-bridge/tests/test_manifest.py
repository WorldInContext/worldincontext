import json
from pathlib import Path

import pytest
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
    assert (manifest["manifest_version"], manifest["database"]) == (2, connection.vendor)
    part, supplier = manifest["tables"]["stock_part"], manifest["tables"]["stock_supplier"]
    assert part["model"] == "stock.Part"
    assert set(part["columns"]) == {"code", "quantity", "supplier_id"}
    assert part["columns"]["code"] == {"type": "varchar(20)", "null": False}
    assert part["columns"]["quantity"]["null"] is True
    assert set(supplier["columns"]) == {"id", "name"}  # not the private phone number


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
    assert auth["session_table"] in auth["tables"]
    assert not auth["tables"].keys() & manifest["tables"].keys()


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
