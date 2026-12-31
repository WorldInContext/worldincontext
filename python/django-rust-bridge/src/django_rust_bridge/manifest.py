"""Describe the tables and columns that a catalog of queries reads, from the Django models."""

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import get_hasher
from django.core.exceptions import FieldDoesNotExist
from django.db import connections
from django.utils import timezone

from . import MANIFEST_VERSION
from .models import EmailLink, Preferences, Session, SignInChallenge
from .queries import ManagerQuery, ManifestError, read_catalog


def build_manifest(catalog_path, using="default"):
    """The manifest of the catalog at ``catalog_path``, as a dict that JSON can hold.

    It holds only what the queries declare in ``reads``, or what their manager reads: a new
    model, or a new field, is never exposed on its own.
    """
    connection = connections[using]
    reads = {}
    for query in read_catalog(catalog_path):
        if "manager" in query:
            needed = ManagerQuery(query).reads(connection)
        else:
            needed = query.get("reads", {})
        for table, columns in needed.items():
            reads.setdefault(table, set()).update(columns)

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
        # Counting rows names no column, but needs the right to read one.
        found, missing = _describe(model, columns or {model._meta.pk.column}, connection)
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
    errors += missing
    hasher = get_hasher()
    tables = {user._meta.db_table: description}
    for model in (Session, EmailLink, Preferences):
        columns = {field.column for field in model._meta.concrete_fields}
        tables[model._meta.db_table], _ = _describe(model, columns, connection)
    return {
        "user_table": user._meta.db_table,
        "user_columns": names,
        "session_table": Session._meta.db_table,
        "email_link_table": EmailLink._meta.db_table,
        "preferences_table": Preferences._meta.db_table,
        **_describe_allauth(tables, connection, errors),
        # The API writes passwords in the default format of Django only.
        "password_iterations": hasher.iterations if hasher.algorithm == "pbkdf2_sha256" else None,
        "sign_up": _describe_sign_up(user),
        "tables": tables,
    }


def _describe_sign_up(user):
    """What Django puts in a new account. None if the API cannot do the same."""
    email = getattr(user, "EMAIL_FIELD", None)
    if email and not any(field.name == email for field in user._meta.local_concrete_fields):
        email = None
    known = {user._meta.pk.name, user.USERNAME_FIELD, "password", email}
    defaults = {}
    for field in user._meta.local_concrete_fields:
        if field.name in known or (field.null and not field.has_default()):
            continue
        if field.default is timezone.now or getattr(field, "auto_now_add", False):
            defaults[field.column] = {"now": True}
            continue
        value = field.get_default()  # an empty text without a default
        if (field.has_default() and callable(field.default)) or not isinstance(
            value, bool | int | str
        ):
            return None
        if value == "" and not field.blank:
            return None  # Django would ask for it
        defaults[field.column] = value
    return {
        "email": email and user._meta.get_field(email).column,
        "defaults": defaults,
    }


def _describe_allauth(tables, connection, errors):
    """The tables of django-allauth, if it is installed. The rows are read by the API alone."""

    def add(label, columns):
        model = apps.get_model(label)
        tables[model._meta.db_table], missing = _describe(model, columns, connection)
        errors.extend(missing)
        return model._meta.db_table

    social = second_factor = None
    if apps.is_installed("allauth.socialaccount"):
        if apps.is_installed("django.contrib.sites"):
            errors.append(
                "The API does not know which social applications belong to which site: "
                "remove django.contrib.sites, or allauth.socialaccount."
            )
        social = {
            "app_table": add(
                "socialaccount.SocialApp",
                {"id", "provider", "provider_id", "name", "client_id", "secret", "settings"},
            ),
            "account_table": add("socialaccount.SocialAccount", {"user_id", "provider", "uid"}),
            "email_table": add("account.EmailAddress", {"user_id", "email", "verified", "primary"}),
        }
    if apps.is_installed("allauth.mfa"):
        columns = {field.column for field in SignInChallenge._meta.concrete_fields}
        second_factor = {
            "authenticator_table": add(
                "mfa.Authenticator",
                {"id", "user_id", "type", "data", "created_at", "last_used_at"},
            ),
            "challenge_table": add("django_rust_bridge.SignInChallenge", columns),
            "codes": _describe_codes(),
        }
    return {"social": social, "second_factor": second_factor}


def _describe_codes():
    """How allauth computes the codes. None if the API cannot do the same."""
    from allauth.mfa import app_settings
    from allauth.mfa.adapter import DefaultMFAAdapter, get_adapter

    adapter = type(get_adapter())
    is_encrypted = (adapter.encrypt, adapter.decrypt) != (
        DefaultMFAAdapter.encrypt,
        DefaultMFAAdapter.decrypt,
    )
    if is_encrypted or not {"totp", "recovery_codes"} <= set(app_settings.SUPPORTED_TYPES):
        return None
    codes = {
        "digits": app_settings.TOTP_DIGITS,
        "period": app_settings.TOTP_PERIOD,
        "recovery_digits": app_settings.RECOVERY_CODE_DIGITS,
        "recovery_count": app_settings.RECOVERY_CODE_COUNT,
    }
    # The numbers that the API can hold.
    if codes["digits"] > 9 or codes["recovery_digits"] > 16 or codes["recovery_count"] > 32:
        return None
    return {"issuer": app_settings.TOTP_ISSUER, **codes}
