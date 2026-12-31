from datetime import date

import pytest
from data_bridge import Changes
from django.core.management import call_command
from django.db import connection
from django_data_bridge.models import Batch, PipelineState, RecordedFact, Run
from django_organizationatlas.models import (
    OrganizationAtlasAddress,
    OrganizationAtlasData,
    OrganizationAtlasOrganization,
)

from worldincontext.economy.companies.loading import OrganizationLoader
from worldincontext.economy.companies.pipelines import known_codes

FIRST, SECOND = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
_VERSION = """id bigint, record_id uuid DEFAULT gen_random_uuid(), organization_id uuid,
    origin text, source text DEFAULT 'Citation',
    known_from timestamptz DEFAULT '2026-01-02', known_to timestamptz,
    valid_from_earliest date, valid_from_latest date, valid_from_precision text DEFAULT 'unknown',
    valid_to_earliest date, valid_to_latest date, valid_to_precision text DEFAULT 'open'"""
FORMER = f"""
CREATE TABLE organizations_organization (id uuid, label text, same_as_id uuid);
CREATE TABLE organizations_codescheme (id bigint, key text);
CREATE TABLE organizations_property (id bigint, key text);
CREATE TABLE organizations_sitekind (id bigint, key text);
CREATE TABLE organizations_code ({_VERSION}, scheme_id bigint, code text);
CREATE TABLE organizations_lifespan ({_VERSION});
CREATE TABLE organizations_statement
    ({_VERSION}, property_id bigint, value text, label text DEFAULT '', number numeric);
CREATE TABLE organizations_site ({_VERSION}, kind_id bigint, country text, place text,
    place_code text DEFAULT '', latitude numeric, longitude numeric, is_approximate boolean);
CREATE TABLE organizations_wantedorganization (scheme_id bigint, code text, reason text);

INSERT INTO organizations_organization VALUES
    ('{FIRST}', 'Durand', NULL), ('{SECOND}', 'Durand SA', '{FIRST}');
INSERT INTO organizations_codescheme VALUES (1, 'siren');
INSERT INTO organizations_property VALUES (1, 'name');
INSERT INTO organizations_sitekind VALUES (1, 'headquarters');
INSERT INTO organizations_code (id, organization_id, origin, scheme_id, code)
    VALUES (1, '{FIRST}', 'known', 1, '111111111');
INSERT INTO organizations_statement
    (id, record_id, organization_id, origin, property_id, value, known_to) VALUES
    (1, '{FIRST}', '{FIRST}', 'known', 1, 'Durant', '2026-02-01'),
    (2, '{FIRST}', '{FIRST}', 'known', 1, 'Durand', NULL),
    (3, '{SECOND}', '{SECOND}', 'by-hand', 1, 'Durand SA', NULL);
INSERT INTO organizations_site (id, organization_id, origin, kind_id, country, place, latitude,
    longitude, is_approximate, valid_to_earliest, valid_to_latest, valid_to_precision)
    VALUES (1, '{FIRST}', 'known', 1, 'FR', 'Dijon', 47.3, 5.04, true,
        '2004-09-01', '2004-09-01', 'day');
INSERT INTO organizations_wantedorganization VALUES
    (1, '222222222', 'Public works'), (1, '111111111', '');
"""


@pytest.fixture
def former(db):
    with connection.cursor() as cursor:
        cursor.execute(FORMER)
    state = PipelineState.objects.create(code="known", name="Known")
    run = Run.objects.create(pipeline=state, batch=Batch.objects.create())
    targets = {
        "a": f"organization:{FIRST}",
        "a/code": "code:1",
        "a/name": "statement:1",  # Corrected by hand since the import.
        "a/site": "site:1",
    }
    for key, target in targets.items():
        digest = RecordedFact.digest(key)
        RecordedFact.objects.create(
            pipeline=state, run=run, key=key, key_digest=digest, fingerprint=digest, target=target
        )


def test_everything_that_was_recorded_is_moved_once(former):
    call_command("move_organizations")
    first, second = OrganizationAtlasOrganization.objects.exclude(source="manual").order_by("pk")
    assert (str(first.uuid), str(second.uuid)) == (FIRST, SECOND)
    assert second.same_as == first
    names = OrganizationAtlasData.objects.filter(data_type__data_type="name")
    assert set(names.values_list("source", "value")) == {
        ("known", "Durand"),
        ("by-hand", "Durand SA"),
    }
    assert names.first().metadata["read_on"] == "2026-01-02"
    site = OrganizationAtlasAddress.objects.get()
    assert site.valid_to == date(2004, 8, 31)  # The last day, no longer the first one after it.
    assert (site.address["city"], site.metadata["is_approximate"]) == ("Dijon", True)
    assert known_codes("siren") == {"111111111", "222222222"}

    # The next import finds what it recorded.
    targets = dict(RecordedFact.objects.values_list("key", "target"))
    loader = OrganizationLoader("known")
    _, failures = loader.apply(Changes(withdrawn=["a/name"]), targets)
    assert not failures
    assert not names.filter(source="known").exists()

    count = OrganizationAtlasOrganization.objects.count()
    call_command("move_organizations")
    assert OrganizationAtlasOrganization.objects.count() == count


def test_an_import_waits_for_the_move(former):
    targets = dict(RecordedFact.objects.values_list("key", "target"))
    with pytest.raises(RuntimeError, match="move_organizations"):
        OrganizationLoader("known").apply(Changes(), targets)


def test_there_is_nothing_to_move_in_a_new_database(db, capsys):
    call_command("move_organizations")
    assert "Nothing to move" in capsys.readouterr().out


def test_the_admin_shows_the_organizations(admin_client, former):
    call_command("move_organizations")
    pk = OrganizationAtlasOrganization.objects.get(uuid=FIRST).pk
    base = "/admin/django_organizationatlas/"
    for page in (
        "",
        "organizationatlasorganization/",
        f"organizationatlasorganization/{pk}/change/",
        "organizationatlasorganization/add/",
        "organizationatlasaddress/add/",
        "organizationatlasperson/add/",
        "organizationatlasorganizationmatch/",
    ):
        assert admin_client.get(base + page).status_code == 200, page
