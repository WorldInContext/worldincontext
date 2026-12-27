"""Describe the tables and columns that a catalog of queries reads, from the Django models."""

import tomllib

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import FieldDoesNotExist
from django.db import connections

from . import MANIFEST_VERSION
from .models import Session


class ManifestError(Exception):
    """The catalog and the models do not agree."""


def build_manifest(catalog_path, using="default"):
    """The manifest of the catalog at ``catalog_path``, as a dict that JSON can hold.

    It holds only what the queries declare in ``reads``: a new model, or a new field, is
    never exposed on its own.
    """
    with open(catalog_path, "rb") as file:
        catalog = tomllib.load(file)
    reads = {}
    for query in catalog.get("query", []):
        for table, columns in query.get("reads", {}).items():
            reads.setdefault(table, set()).update(columns)

    connection = connections[using]
    models = {
        model._meta.db_table: model
        for model in apps.get_models(include_auto_created=True)
        if not model._meta.proxy
    }
    errors = []
    tables = {}
    for table, columns in sorted(reads.items()):
        model = models.get(table)
        if model is None:
            errors.append(f"No model has the table {table}.")
            continue
        found, missing = _describe(model, columns, connection)
        errors += missing
        tables[table] = found
    auth = _describe_auth(connection, errors)
    if errors:
        raise ManifestError("\n".join(sorted(errors)))
    return {
        "manifest_version": MANIFEST_VERSION,
        "database": connection.vendor,
        "tables": tables,
        "auth": auth,
    }


def _describe(model, columns, connection):
    """The columns of a table, and an error for each one that does not exist."""
    fields = {field.column: field for field in model._meta.local_concrete_fields}
    errors = [f"{model._meta.label} has no column {column}." for column in columns - fields.keys()]
    description = {
        "model": model._meta.label,
        "columns": {
            column: {"type": fields[column].db_type(connection), "null": fields[column].null}
            for column in sorted(columns & fields.keys())
        },
    }
    return description, errors


def _describe_auth(connection, errors):
    """What signing in needs, apart from the tables that queries may read."""
    user = get_user_model()
    names = {
        "id": user._meta.pk.column,
        "username": user._meta.get_field(user.USERNAME_FIELD).column,
        "password": user._meta.get_field("password").column,
    }
    try:
        names["is_active"] = user._meta.get_field("is_active").column
    except FieldDoesNotExist:
        names["is_active"] = None  # Django then considers every account active
    description, missing = _describe(user, set(names.values()) - {None}, connection)
    session, _ = _describe(
        Session, {field.column for field in Session._meta.concrete_fields}, connection
    )
    errors += missing
    return {
        "user_table": user._meta.db_table,
        "user_columns": names,
        "session_table": Session._meta.db_table,
        "tables": {user._meta.db_table: description, Session._meta.db_table: session},
    }
