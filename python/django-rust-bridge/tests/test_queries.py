"""What a manager can describe for Rust, and what is refused instead of being wrong."""

import datetime
import itertools

import pytest
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import connection, models
from django.db.models import Case, Count, Exists, OuterRef, Q, Subquery, Value, When
from django.db.models.expressions import RawSQL
from django.db.models.functions import Now
from django.utils import timezone
from stock.models import Part, PartQuerySet, Supplier
from test_manifest import CATALOG

from django_rust_bridge.manifest import build_manifest
from django_rust_bridge.queries import ManagerQuery, ManifestError, manager_queries

pytestmark = pytest.mark.django_db
postgresql = pytest.mark.skipif(connection.vendor != "postgresql", reason="Rust reads PostgreSQL")

INTEGER = {"name": "at_least", "type": "integer"}
TEXT = {"name": "text", "type": "text", "required": False}


@pytest.fixture
def stock():
    suppliers = [Supplier.objects.create(name=name) for name in ("Acme", "Bolts & co", "Empty")]
    for number, code in enumerate(["bolt", "Belt 50%", "gear_a", "gearXa", "back\\slash", "fan"]):
        Part.objects.create(
            code=code, quantity=[500, 12, 0, 12, 7, None][number], supplier=suppliers[number % 2]
        )


@pytest.fixture
def describe(monkeypatch):
    """A query of the catalog, for a manager method written in the test."""

    def describe(method, *parameters, output=None, order_by=("code",), **options):
        monkeypatch.setattr(PartQuerySet, "tried", method, raising=False)
        # The manager copied the methods of the QuerySet when its class was made.
        manager = type(Part.objects)
        monkeypatch.setattr(
            manager, "tried", lambda self, **kw: self.get_queryset().tried(**kw), raising=False
        )
        return ManagerQuery(
            {
                "id": "tried",
                "manager": "stock.Part.objects.tried",
                "sql": "tried.sql",
                "parameters": list(parameters),
                "output": output or {"code": "text"},
                "order_by": list(order_by),
                "max_rows": 100,
                "timeout_ms": 100,
                **options,
            }
        )

    return describe


def run_exported(query, **values):
    """Run the exported SQL as Rust does: outside the ORM, with typed values, then sorted."""
    from psycopg import ClientCursor

    types = {"text": "text", "integer": "bigint"}
    declared = [types[parameter["type"]] for parameter in query.parameters]
    order = ", ".join(
        f'q."{item.removesuffix(" desc")}"{" DESC" * item.endswith(" desc")}'
        for item in query.order_by
    )
    columns = ", ".join(f'q."{name}"' for name in query.output)
    sql = f"SELECT {columns} FROM (\n{query.sql(connection)}\n) AS q ORDER BY {order}"
    signature = f"({', '.join(declared)})" if declared else ""
    marks = f"({', '.join(['%s'] * len(declared))})" if declared else ""
    connection.ensure_connection()
    with ClientCursor(connection.connection) as cursor:
        cursor.execute(f"PREPARE exported {signature} AS {sql}")
        given = [values.get(parameter["name"]) for parameter in query.parameters]
        rows = cursor.execute(f"EXECUTE exported {marks}", given).fetchall()
        cursor.execute("DEALLOCATE exported")
    return rows


def run_django(query, **values):
    given = {p["name"]: values.get(p["name"]) for p in query.parameters}
    return [tuple(row[name] for name in query.output) for row in query.queryset(given)]


def assert_same(query, **values):
    rows = run_exported(query, **values)
    assert rows == run_django(query, **values), values
    return rows


@postgresql
def test_the_back_office_and_rust_have_the_same_rows(stock):
    search, totals = manager_queries(CATALOG)
    texts = [None, "", "b", "GEAR", "gear_", "%", "\\", "nothing", "'"]
    found = {
        (at_least, text): len(assert_same(search, at_least=at_least, text=text))
        for at_least, text in itertools.product([-1, 0, 12, 1000], texts)
    }
    # An optional parameter that is absent does not filter, and % is not a wildcard.
    assert (found[0, None], found[0, "gear_"], found[0, "%"], found[0, "\\"]) == (5, 1, 1, 1)
    assert assert_same(totals) == [("Acme", 3, 507), ("Bolts & co", 3, 24), ("Empty", 0, None)]


@postgresql
def test_what_the_orm_can_compute_is_exported(stock, describe):
    def busy(self, at_least, text):
        same = Part.objects.filter(supplier=OuterRef("supplier")).order_by("-quantity")
        return self.filter(
            Q(quantity__lt=at_least + 1) | Q(code__in=["100% 'fan'", "fan"]),
            Exists(
                Supplier.objects.filter(pk=OuterRef("supplier"), name__contains="%")
                | (Supplier.objects.filter(pk=OuterRef("supplier"), phone=""))
            ),
        ).annotate(
            best=Subquery(same.values("code")[:1]),
            level=Case(When(quantity__gte=at_least, then=Value("$1 high")), default=Value("low")),
            today=Now(),
            parts=Count("supplier__part"),
        )

    query = describe(
        busy,
        INTEGER,
        TEXT | {"required": True},
        output={"code": "text", "best": "text", "level": "text", "parts": "integer"},
    )
    with pytest.raises(ManifestError, match="does not use 'text'"):
        query.sql(connection)
    query = describe(
        lambda self, at_least: busy(self, at_least, None), INTEGER, output=query.output
    )
    rows = assert_same(query, at_least=12)
    # PostgreSQL sorts NULL as the largest quantity: the fan comes first.
    assert ("Belt 50%", "fan", "$1 high", 3) in rows and len(rows) == 5


@postgresql
def test_a_manager_can_cut_combine_or_empty_its_rows(stock, describe):
    first = describe(lambda self: self.order_by("-quantity", "code")[:2])
    first_rows = run_exported(first)  # NULL is the largest value for PostgreSQL
    assert first_rows == [("bolt",), ("fan",)]
    with pytest.raises(ManifestError, match="cannot sort again"):
        first.queryset({})
    joined = describe(
        lambda self, at_least: self.filter(quantity__gte=at_least).union(self.filter(code="fan")),
        INTEGER,
    )
    assert assert_same(joined, at_least=500) == [("bolt",), ("fan",)]
    nothing = describe(
        lambda self, text: self.none() if text is None else self.filter(code=text), TEXT
    )
    assert assert_same(nothing) == []
    assert assert_same(nothing, text="fan") == [("fan",)]


def test_a_column_that_only_sorts_is_read_but_not_returned(describe):
    query = describe(lambda self: self.all(), order_by=["quantity desc"])
    assert query.reads(connection) == {"stock_part": {"code", "quantity"}}


def test_every_column_that_the_sql_needs_is_found(describe):
    def nested(self, at_least):
        best = Supplier.objects.filter(pk=OuterRef("supplier")).order_by("phone").values("pk")
        return self.annotate(best=Subquery(best[:1])).filter(quantity=at_least, best__gt=0)

    assert describe(nested, INTEGER).reads(connection) == {
        "stock_part": {"code", "quantity", "supplier_id"},
        "stock_supplier": {"id", "phone"},
    }


def test_the_manifest_has_what_the_managers_read():
    columns = build_manifest(CATALOG)["tables"]["stock_part"]["columns"]
    assert "id" in columns  # counted by a manager alone


@pytest.mark.parametrize(
    ("method", "reason"),
    [
        (lambda self, at_least: self.filter(quantity=5) if at_least else self, "in Python"),
        (lambda self, at_least: self if at_least == 1 else self.none(), "in Python"),
        (lambda self, at_least: self if at_least in (1, 2) else self.none(), "in Python"),
        (lambda self, at_least: self if at_least > 1 else self.none(), "in Python"),
        (lambda self, at_least: self.filter(quantity=int(at_least)), "in Python"),
        (lambda self, at_least: self.filter(code=f"part {at_least}"), "in Python"),
        (lambda self, at_least: self.filter(quantity__gte=at_least)[:at_least], "in Python"),
        (lambda self, at_least: self.filter(code=at_least.lower()), "no attribute"),
        (lambda self, at_least: self.all(), "does not use 'at_least'"),
        (lambda self, at_least: self.none(), "never returns a row"),
        (lambda self, at_least: list(self), "runs a query"),
        (lambda self, at_least: self if self.exists() else self.none(), "runs a query"),
        (lambda self, at_least: self.filter(quantity=at_least).count(), "runs a query"),
        (lambda self, at_least: None, "does not return a QuerySet"),
        (lambda self: self.all(), "unexpected keyword"),
        (lambda self, at_least: self.filter(colour=at_least), "Cannot resolve"),
        (lambda self, at_least: self.filter(quantity=RawSQL("%s", [1])), "raw SQL"),
        (lambda self, at_least: self.extra(where=["quantity = 1"]), "raw SQL"),
        (lambda self, at_least: self.select_for_update(), "cannot lock"),
    ],
)
def test_what_would_be_wrong_once_exported_is_refused(describe, method, reason):
    with pytest.raises((ManifestError, AttributeError), match=reason):
        describe(method, INTEGER).reads(connection)


@postgresql
@pytest.mark.parametrize(
    "now", [timezone.now, datetime.date.today, lambda: datetime.datetime.now().time()]
)
def test_a_moment_computed_by_python_is_refused(describe, now):
    with pytest.raises(ManifestError, match="Now()"):
        describe(lambda self: self.annotate(now=Value(now())).filter(now__lt=Now())).reads(
            connection
        )


@pytest.mark.parametrize(
    ("output", "reason"),
    [
        ({"quantity": "boolean"}, "declare it as decimal or integer or text"),
        ({"code": "integer"}, "declare it as text"),
        ({"colour": "text"}, "Cannot resolve"),
        ({"wait": "text"}, "only a query in SQL"),
        ({"secret": "text"}, "Python computes"),
    ],
)
def test_the_types_of_the_catalog_are_checked(describe, output, reason):
    class Secret(models.TextField):
        def from_db_value(self, value, expression, connection):
            return value[::-1]

    def method(self):
        return self.annotate(
            wait=Value(datetime.timedelta(1)), secret=Value("terces", output_field=Secret())
        )

    with pytest.raises(ManifestError, match=reason):
        describe(method, output=output, order_by=["id"]).reads(connection)


def test_mistakes_of_the_catalog_are_named(describe):
    for options, reason in [
        ({"manager": "stock.Part.objects.missing"}, "no manager method"),
        ({"manager": "stock.Part.search"}, "no manager method"),
        ({"reads": {}}, "remove it"),
    ]:
        with pytest.raises(ManifestError, match=reason):
            describe(lambda self: self.all(), **options).reads(connection)
    many = [TEXT | {"name": name} for name in "abcd"]
    with pytest.raises(ManifestError, match="3 optional"):
        describe(lambda self: self.all(), *many)
    with pytest.raises(ManifestError, match="'sql' is missing"):
        ManagerQuery({"id": "one", "manager": "stock.Part.objects.all"})


@postgresql
def test_command_writes_the_sql_then_checks(tmp_path):
    path, sql = tmp_path / "catalog.toml", tmp_path / "search_parts.sql"
    path.write_text(CATALOG.read_text())
    call_command("export_manifest", path)
    assert sql.read_text() == CATALOG.with_name("search_parts.sql").read_text()
    call_command("export_manifest", path, check=True)
    sql.write_text(sql.read_text().replace(">=", ">"))
    with pytest.raises(CommandError, match="search_parts.sql is not up to date"):
        call_command("export_manifest", path, check=True)
    sql.write_text("SELECT 'by hand'")
    with pytest.raises(CommandError, match="was not written by this command"):
        call_command("export_manifest", path)
    assert sql.read_text() == "SELECT 'by hand'"


@postgresql
def test_two_queries_cannot_write_the_same_file(tmp_path):
    path = tmp_path / "catalog.toml"
    path.write_text(CATALOG.read_text().replace("supplier_totals.sql", "search_parts.sql"))
    with pytest.raises(CommandError, match="Two queries write"):
        call_command("export_manifest", path)


@pytest.mark.skipif(connection.vendor == "postgresql", reason="PostgreSQL is exported")
def test_other_databases_are_refused(tmp_path):
    path = tmp_path / "catalog.toml"
    path.write_text(CATALOG.read_text())
    with pytest.raises(CommandError, match="only runs PostgreSQL"):
        call_command("export_manifest", path)
    assert not (tmp_path / "manifest.json").exists()


TRY = "/admin/django_boosted/boostedview/try-queries/"


def test_the_administration_tries_a_query(admin_client, stock):
    assert TRY in admin_client.get("/admin/").text
    page = admin_client.get(TRY).text
    assert "search_parts" in page and "parts_in_stock" not in page  # that one is not a manager
    page = admin_client.get(TRY, {"query": "search_parts"}).text
    assert "stock.Part.objects.search" in page and "supplier_name" not in page
    values = {"query": "search_parts", "run": "Run", "p-at_least": "0", "p-text": "GEAR"}
    answer = admin_client.get(TRY, values)
    assert answer.context["rows"] == [["gearXa", 12, "Bolts & co"], ["gear_a", 0, "Acme"]]
    answer = admin_client.get(TRY, values | {"p-text": ""})
    assert len(answer.context["rows"]) == 5
    answer = admin_client.get(TRY, values | {"p-at_least": "x"})
    assert "Enter a whole number" in answer.text and "rows" not in answer.context


def test_the_administration_shows_the_limits_of_a_query(admin_client, stock, settings, tmp_path):
    path = tmp_path / "catalog.toml"
    path.write_text(CATALOG.read_text().replace("max_rows = 1000", "max_rows = 2"))
    settings.RUST_BRIDGE_CATALOGS = [path]
    page = admin_client.get(TRY, {"query": "supplier_totals", "run": "Run"}).text
    assert "More than 2 rows" in page and "Empty" not in page
    path.write_text(path.read_text().replace("objects.with_totals", "objects.missing"))
    page = admin_client.get(TRY, {"query": "supplier_totals", "run": "Run"}).text
    assert "there is no manager method" in page


def test_only_superusers_try_queries(client, admin_client, settings):
    staff = get_user_model().objects.create_user("staff", is_staff=True)
    client.force_login(staff)
    assert client.get(TRY).status_code == 403
    settings.RUST_BRIDGE_CATALOGS = []
    assert admin_client.get(TRY).status_code == 403
