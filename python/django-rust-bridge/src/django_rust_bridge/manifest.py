"""Describe the tables and columns that a catalog of queries reads, from the Django models."""

import tomllib

from django.apps import apps
from django.db import connections

from . import MANIFEST_VERSION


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
        fields = {field.column: field for field in model._meta.local_concrete_fields}
        errors += [
            f"{model._meta.label} has no column {column}." for column in columns - fields.keys()
        ]
        tables[table] = {
            "model": model._meta.label,
            "columns": {
                column: {
                    "type": fields[column].db_type(connection),
                    "null": fields[column].null,
                }
                for column in sorted(columns & fields.keys())
            },
        }
    if errors:
        raise ManifestError("\n".join(sorted(errors)))
    return {"manifest_version": MANIFEST_VERSION, "database": connection.vendor, "tables": tables}
