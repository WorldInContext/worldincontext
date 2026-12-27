import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.urls import reverse

from django_providerkit_api.models import ApiField, ApiParameter, ApiSource
from django_providerkit_api.secrets import SecretError

ADMIN = "admin:django_providerkit_api_apisource_"
SECRET = "s3cret-key"


@pytest.fixture
def api(monkeypatch, settings):
    """A local API, and the description of what it gives."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self)
            self.send_response(200)
            self.end_headers()
            rows = [{"at": {"id": "FR"}, "v": 1.5, "s": "A"}, {"at": {}, "v": 2, "s": "A"},
                    {"at": {"id": "DE"}, "v": None, "s": "B"}]  # fmt: skip
            self.wfile.write(json.dumps({"rows": rows}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    settings.PROVIDERKIT_API_TRUSTED_HOSTS = ["127.0.0.1"]
    yield (
        {
            "name": "numbers",
            "display_name": "Numbers",
            "publisher": "Someone",
            "license": "CC0",
            "license_url": "",
            "citation": "Someone, numbers",
            "site_url": "",
            "documentation_url": "",
            "config": {
                "url": f"http://127.0.0.1:{server.server_port}/data",
                "params": {"format": "json"},
                "headers": {"X-Test": "1"},
                "records": "rows",
                "fields": {
                    "place": {"path": "at.id"},
                    "value": {"path": "v", "type": "decimal"},
                    "status": {"path": "s", "choices": {"A": "sure", "B": "not sure"}},
                },
                "rules": [{"path": "v", "test": "filled"}],
            },
        },
        seen,
    )
    server.shutdown()
    server.server_close()


@pytest.fixture
def source(api, db):
    return ApiSource.load(api[0])


def login(client, *codenames, superuser=False):
    user = get_user_model().objects.create_user("u", is_staff=True, is_superuser=superuser)
    user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
    client.force_login(user)


def test_a_description_survives_the_database(source):
    exported = source.export()
    again = ApiSource.load(json.loads(json.dumps(exported)))
    assert again.pk == source.pk
    assert again.export() == exported
    assert again.get_digest() == source.get_digest()
    assert exported["config"]["fields"]["status"]["choices"] == {"A": "sure", "B": "not sure"}


def test_the_digest_follows_the_mapping(source):
    before = source.get_digest()
    source.fields.filter(name="value").update(multiplier="1000")
    assert ApiSource.objects.get().get_digest() != before


def test_the_provider_reads_the_records(source, tmp_path):
    provider = source.get_provider()
    provider.fetch(tmp_path / "file")
    good, bad = provider.read(tmp_path / "file")
    assert good.values["place"] == "FR"
    assert "no value at 'at.id'" in bad.reason
    assert (provider.name, provider.license) == ("numbers", "CC0")


def test_the_key_is_encrypted_and_tied_to_its_site(source, settings):
    source.auth_kind = "bearer"
    source.set_secret(SECRET)
    source.save()
    stored = ApiSource.objects.get()
    assert SECRET not in stored.encrypted_secret
    assert stored.get_provider().secret == SECRET
    assert SECRET not in json.dumps(stored.export())
    assert ApiSource.load(stored.export()).get_provider().secret == SECRET

    former = settings.SECRET_KEY
    settings.SECRET_KEY = "another"
    with pytest.raises(SecretError, match="Type it again"):
        stored.get_provider()
    settings.SECRET_KEY_FALLBACKS = [former]
    assert stored.get_provider().secret == SECRET

    stored.url = "https://attacker.example/"
    with pytest.raises(SecretError, match="was typed for http://127"):
        stored.get_provider()


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Not A Code"},
        {"license": ""},
        {"class": "os.system"},
        {"config": {"url": "file:///etc/passwd"}},
        {"config": {"url": "https://example.org", "params": {"api_key": "abc"}}},
        {"config": {"url": "https://example.org", "headers": {"Authorization": "abc"}}},
        {"config": {"url": "https://example.org", "auth": {"kind": "query"}}},
    ],
)
def test_a_wrong_description_changes_nothing(source, change):
    before = source.export()
    with pytest.raises(ValidationError):
        ApiSource.load(before | change)
    assert ApiSource.objects.get().export() == before


def test_the_model_names_the_field_to_correct():
    source = ApiSource(url="https://example.org", pagination_kind="page")
    with pytest.raises(ValidationError) as error:
        source.clean()
    assert list(error.value.message_dict) == ["pagination_param"]
    for wrong in (
        ApiField(name="a", path="x", choices="A: reported"),
        ApiField(name="a"),
        ApiParameter(name="Host", kind="header", value="x"),
    ):
        with pytest.raises(ValidationError):
            wrong.clean()


def form_data(client, source):
    """What a browser would send back from the page of a source."""
    page = client.get(reverse(f"{ADMIN}change", args=[source.pk]))
    data = {}
    formsets = [inline.formset for inline in page.context["inline_admin_formsets"]]
    forms = [page.context["adminform"].form]
    for formset in formsets:
        forms += [formset.management_form, *formset.forms]
    for form in forms:
        for bound in form:
            value = bound.value()
            if value is not None and value is not False and "__prefix__" not in bound.html_name:
                data[bound.html_name] = value
    return page, data


def test_the_admin_never_shows_the_key(client, source):
    login(client, superuser=True)
    change = reverse(f"{ADMIN}change", args=[source.pk])
    _, data = form_data(client, source)
    wrong = client.post(change, data | {"secret": SECRET})
    assert "Choose how to send the key" in wrong.text
    assert SECRET not in wrong.text

    answer = client.post(change, data | {"secret": SECRET, "auth_kind": "bearer"})
    assert answer.status_code == 302, answer.text
    source.refresh_from_db()
    token = source.encrypted_secret
    assert source.get_provider().secret == SECRET

    page, data = form_data(client, source)
    assert "A key is recorded" in page.text
    assert SECRET not in page.text and token not in page.text
    assert client.post(change, data).status_code == 302
    source.refresh_from_db()
    assert source.encrypted_secret == token

    moved = client.post(change, data | {"url": "https://attacker.example/"})
    assert "type the key again" in moved.text
    assert client.post(change, data | {"forget_secret": "on"}).status_code == 302
    source.refresh_from_db()
    assert not source.has_secret


def test_the_fields_of_the_project_are_offered(client, source):
    login(client, superuser=True)
    page, _ = form_data(client, source)
    assert '<option value="day">Day</option>' in page.text
    # Not a field of the project, but the source has it already.
    assert '<option value="status" selected>status</option>' in page.text


def test_try_shows_the_records_and_records_nothing(client, source, api):
    url = reverse(f"{ADMIN}try_view", args=[source.pk])
    login(client, "view_apisource")
    assert client.get(url).status_code == 403
    assert not api[1]
    get_user_model().objects.all().delete()
    login(client, "change_apisource", "view_apisource")
    page = client.get(url).text
    assert "holds 3 records" in page
    assert "skip 1 of them" in page
    assert "<td>1.5</td>" in page
    assert "no value at &#x27;at.id&#x27;" in page
    assert "<code>at.id</code>" in page
    ApiSource.objects.update(records="nowhere")
    assert "It holds: rows" in client.get(url).text


def test_a_source_travels_as_json(client, source):
    login(client, superuser=True)
    exported = client.get(reverse(f"{ADMIN}export_view", args=[source.pk])).json()
    source.delete()
    load = reverse(f"{ADMIN}load_view")
    assert client.get(load).status_code == 200
    answer = client.post(load, {"description": json.dumps(exported)})
    assert answer.status_code == 302, answer.text
    assert ApiSource.objects.get().export() == exported
    bad = client.post(load, {"description": json.dumps(exported | {"name": "No"})})
    assert "Use a form like my-source" in bad.text


def test_replacing_a_source_needs_the_right_to_change_it(client, source):
    login(client, "add_apisource", "view_apisource")
    data = {"description": json.dumps(source.export() | {"publisher": "Other"})}
    client.post(reverse(f"{ADMIN}load_view"), data)
    source.refresh_from_db()
    assert source.publisher == "Someone"


@pytest.mark.django_db
def test_the_command_loads_files(api, tmp_path, capsys):
    path = tmp_path / "numbers.json"
    path.write_text(json.dumps(api[0]))
    call_command("load_api_source", path)
    assert ApiSource.objects.get().code == "numbers"
    path.write_text("{}")
    with pytest.raises(CommandError):
        call_command("load_api_source", path)
