"""Turn the methods of managers into queries of a catalog, that Rust runs without Django."""

import itertools
import re
import sys
import tomllib
from contextlib import ExitStack, contextmanager
from datetime import date, time

from django.apps import apps
from django.core.exceptions import EmptyResultSet, FieldError
from django.db import NotSupportedError, connections, models
from django.db.models.expressions import Col, RawSQL
from django.db.models.sql.datastructures import BaseTable, Join
from django.db.models.sql.where import ExtraWhere

HEADER = "-- Written by export_manifest from "
# Each optional parameter doubles the size of the SQL.
MAX_OPTIONAL = 3

PARAMETER_FIELDS = {
    "text": models.TextField,
    "integer": models.IntegerField,
    "date": models.DateField,
    "timestamp": models.DateTimeField,
    "uuid": models.UUIDField,
}
# The first field that matches wins: a DateTimeField is also a DateField. The type of the catalog
# must keep the value as it is: an "integer" would silently round a decimal.
OUTPUT_TYPES = (
    (models.BooleanField, {"boolean"}),
    ((models.IntegerField, models.AutoField), {"integer", "decimal", "text"}),
    ((models.DecimalField, models.FloatField), {"decimal", "text"}),
    (models.DateTimeField, {"timestamp"}),
    (models.DateField, {"date"}),
    (models.UUIDField, {"uuid", "text"}),
    (models.JSONField, {"json"}),
    ((models.CharField, models.TextField), {"text"}),
)


class ManifestError(Exception):
    """The catalog and the models do not agree."""


def read_catalog(path):
    """The queries of a catalog, as written in it."""
    with open(path, "rb") as file:
        return tomllib.load(file).get("query", [])


def manager_queries(path):
    """The queries of a catalog that a manager describes."""
    return [ManagerQuery(query) for query in read_catalog(path) if "manager" in query]


def build_sql(catalog_path, using="default"):
    """The SQL of the queries that a manager describes, by path of file."""
    connection = connections[using]
    files = {}
    for query in manager_queries(catalog_path):
        path = catalog_path.parent / query.file
        if path in files:
            raise ManifestError(f"Two queries write {query.file}.")
        files[path] = query.sql(connection)
    return files


class Parameter(models.Expression):
    """Stands for a value that is only known when Rust runs the query.

    The ORM accepts it wherever it accepts an expression. Python cannot look at it: the answer
    would be written in the SQL for good.
    """

    def __init__(self, name, position, output_field):
        super().__init__(output_field=output_field)
        self.name = name
        self.position = position

    def as_sql(self, compiler, connection):
        return f"${self.position}", ()

    def get_group_by_cols(self):
        return []

    def __repr__(self):
        return f"Parameter({self.name})"

    def _unknown(self, *args):
        raise ManifestError(
            f"it uses the value of {self.name!r} in Python, which is only known when Rust runs "
            "the query: use it in the ORM alone, with Case and When for a condition"
        )

    __int__ = __index__ = __float__ = __str__ = __format__ = _unknown
    __len__ = __iter__ = __contains__ = __getitem__ = _unknown
    __lt__ = __le__ = __gt__ = __ge__ = _unknown

    def __bool__(self):
        return True if _called_by_django() else self._unknown()

    def __eq__(self, other):
        if isinstance(other, models.Expression) or _called_by_django():
            return super().__eq__(other)
        return self._unknown()

    __hash__ = models.Expression.__hash__


def _called_by_django():
    """Whether the ORM handles a parameter, as any other expression, rather than a manager."""
    return sys._getframe(2).f_globals.get("__name__", "").startswith("django.")


class ManagerQuery:
    """A query of the catalog whose ``manager`` is ``app.Model.manager.method``."""

    def __init__(self, definition):
        self.id = definition.get("id")
        try:
            self.source = definition["manager"]
            self.file = definition["sql"]
            self.output = definition["output"]
            self.order_by = definition["order_by"]
            self.max_rows = definition["max_rows"]
            self.parameters = definition.get("parameters", [])
            self.fields = {p["name"]: PARAMETER_FIELDS[p["type"]] for p in self.parameters}
        except KeyError as error:
            raise self._error(f"{error} is missing or unknown") from error
        if "reads" in definition:
            raise self._error("reads is found by Django: remove it")
        self.optional = [p["name"] for p in self.parameters if not p.get("required", True)]
        if len(self.optional) > MAX_OPTIONAL:
            raise self._error(f"a manager can have {MAX_OPTIONAL} optional parameters at most")

    def _error(self, reason):
        return ManifestError(f"Query {self.id}: {reason}.")

    def queryset(self, values):
        """What the manager answers to ``values``, a dict by parameter, with the same columns
        and the same order as Rust. Django runs it: this is how the back office uses it."""
        ordering = [
            f"-{item.removesuffix(' desc')}" if item.endswith(" desc") else item
            for item in self.order_by
        ]
        rows = self._call(values)
        if rows.query.is_sliced or rows.query.distinct_fields:
            raise self._error("Django cannot sort again the rows that the manager has cut")
        return rows.order_by(*ordering)

    def _call(self, values):
        """The rows of the manager, reduced to the columns that the catalog names."""
        try:
            app, model, manager, method = self.source.split(".")
            method = getattr(apps.get_model(app, model)._meta.managers_map[manager], method)
        except (ValueError, LookupError, AttributeError) as error:
            raise self._error(f"there is no manager method {self.source}") from error
        columns = [*self.output, *(item.removesuffix(" desc") for item in self.order_by)]
        rows = method(**values)
        if not isinstance(rows, models.QuerySet):
            raise self._error(f"{self.source} does not return a QuerySet")
        return rows.values(*dict.fromkeys(columns))

    def reads(self, connection):
        """The columns that the database reads for this query, by table."""
        return self._compile(connection)[1]

    def sql(self, connection):
        """One SELECT with $1, $2… for the parameters."""
        if connection.vendor != "postgresql":
            raise self._error("Rust only runs PostgreSQL: export it from this database")
        from django.db.backends.postgresql.psycopg_any import sql as postgresql

        variants, _ = self._compile(connection)
        # As Django does for its migrations: this needs no server.
        rendered = [sql % tuple(map(postgresql.quote, params)) for sql, params in variants]
        return f"{HEADER}{self.source}: do not edit.\n" + "\nUNION ALL\n".join(rendered) + "\n"

    def _compile(self, connection):
        """The SQL and its constants, for each set of optional parameters that can be given.

        A manager often tests whether an optional parameter is None. Both answers are compiled,
        and the database keeps the one that applies.
        """
        variants, reads = [], {}
        for given in itertools.product([True, False], repeat=len(self.optional)):
            is_given = dict(zip(self.optional, given, strict=True))
            values = {
                name: Parameter(name, position, field()) if is_given.get(name, True) else None
                for position, (name, field) in enumerate(self.fields.items(), 1)
            }
            conditions = [
                f"{_placeholder(self.fields, name)} IS {'NOT ' if there else ''}NULL"
                for name, there in is_given.items()
            ]
            try:
                with _no_query(), _recording(connection, reads):
                    variants.append(self._select(self._call(values), conditions, connection))
            except EmptyResultSet:
                continue  # none(): these parameters give no row
            except (ManifestError, FieldError, NotSupportedError, TypeError, ValueError) as error:
                if str(error).startswith("Query "):
                    raise
                raise self._error(str(error).rstrip(".")) from error
        if not variants:
            raise self._error("it never returns a row")
        # The constants are still apart: every $ is a parameter.
        used = set(re.findall(r"\$\d+", " ".join(sql for sql, _ in variants)))
        for name in self.fields:
            if _placeholder(self.fields, name) not in used:
                raise self._error(f"the manager does not use {name!r}")
        return variants, reads

    def _select(self, rows, conditions, connection):
        query = rows.query
        if query.select_for_update:
            raise ManifestError("Rust cannot lock rows: remove select_for_update")
        query.clear_ordering(force=False)  # the catalog gives the order, unless rows are cut
        compiler = query.get_compiler(connection=connection)
        sql, params = compiler.as_sql(with_col_aliases=True)
        for value in params:
            if isinstance(value, Parameter):
                value._unknown()
            if isinstance(value, date | time):
                raise ManifestError(
                    f"{value} would be written in the SQL for good. For the current time, use "
                    "Now() from django.db.models.functions; for another one, use a parameter"
                )
        quote = connection.ops.quote_name
        selected = []
        for name, (expression, _, alias) in zip(query.selected, compiler.select, strict=True):
            if name in self.output:
                self._check_output(name, expression.output_field)
            selected.append(f"{quote(alias)} AS {quote(name)}")
        where = f"\nWHERE {' AND '.join(conditions)}" if conditions else ""
        # Nothing here comes from a user: the SQL is Django's, and the names are the developer's.
        text = f"SELECT {', '.join(selected)}\nFROM (\n{sql}\n) AS variant{where}"  # nosec B608
        return text, params

    def _check_output(self, name, field):
        declared = self.output[name]
        if hasattr(field, "from_db_value") and not isinstance(field, models.JSONField):
            raise ManifestError(f"Python computes the value of {name!r}, and Rust cannot")
        for kind, types in OUTPUT_TYPES:
            if isinstance(field, kind):
                if declared not in types:
                    raise ManifestError(
                        f"{name!r} is a {type(field).__name__}: declare it as "
                        f"{' or '.join(sorted(types))}, not {declared}"
                    )
                return
        raise ManifestError(
            f"{name!r} is a {type(field).__name__}, which only a query in SQL can return"
        )


def _placeholder(fields, name):
    return f"${list(fields).index(name) + 1}"


@contextmanager
def _no_query():
    """Refuse the queries that a manager runs by itself: their answer would never change again."""

    def refuse(execute, sql, params, many, context):
        raise ManifestError(
            "it runs a query while it is exported, whose answer would be written in the SQL for "
            "good: use Subquery, Exists or a join"
        )

    with ExitStack() as stack:
        for connection in connections.all():
            stack.enter_context(connection.execute_wrapper(refuse))
        yield


@contextmanager
def _recording(connection, reads):
    """Note in ``reads`` every column that Django writes in the SQL, subqueries included."""

    def note(table, *columns):
        reads.setdefault(table, set()).update(columns)

    original = connection.ops.compiler

    def compiler(name):
        class Recording(original(name)):  # type: ignore[misc]
            def compile(self, node):
                if isinstance(node, RawSQL | ExtraWhere):
                    raise ManifestError(
                        "Django cannot tell which columns raw SQL reads: write the whole query "
                        "in SQL, without manager"
                    )
                if isinstance(node, Col):
                    note(node.target.model._meta.db_table, node.target.column)
                elif isinstance(node, BaseTable):
                    note(node.table_name)
                elif isinstance(node, Join):
                    parent = self.query.alias_map[node.parent_alias].table_name
                    for ours, theirs in node.join_cols:
                        note(parent, ours)
                        note(node.table_name, theirs)
                return super().compile(node)

        return Recording

    connection.ops.compiler = compiler
    try:
        yield
    finally:
        del connection.ops.compiler
