"""Copy the APIs described before ProviderKit 1.1.8, with their keys."""

from django.db import migrations

_AUDIT = "created_at, updated_at, created_by, updated_by"
_SOURCE = f"""
    {_AUDIT}, code, display_name, publisher, license, license_url, citation, site_url,
    documentation_url, url, format, delimiter, encoding, records, pause, pagination_kind,
    pagination_param, pagination_start, pagination_size_param, pagination_size,
    pagination_path, pagination_total
"""
_PARTS = {
    "apiparameter": "kind, name, value",
    "apifield": "name, path, constant, type, choices, date_format, decimal_mark, multiplier, "
    "decimals, required",
    "apirule": "path, test, value, otherwise",
}


def _of_former(columns):
    return ", ".join(f"former.{name.strip()}" for name in columns.split(","))


def copy_apis(apps, schema_editor):
    connection = schema_editor.connection
    if "django_providerkit_api_apisource" not in connection.introspection.table_names():
        return
    with connection.cursor() as cursor:
        # An API with the same code is already the new one: it is left as it is.
        cursor.execute("""
            CREATE TEMPORARY TABLE copied ON COMMIT DROP AS
            SELECT id, code FROM django_providerkit_api_apisource
            WHERE code NOT IN (SELECT code FROM django_providerkit_apisource)
        """)
        cursor.execute(f"""
            INSERT INTO django_providerkit_apisource ({_SOURCE}, base)
            SELECT {_of_former(_SOURCE)}, ''
            FROM django_providerkit_api_apisource AS former JOIN copied USING (id)
            ORDER BY former.id
        """)
        for name, columns in _PARTS.items():
            cursor.execute(f"""
                INSERT INTO django_providerkit_{name} (source_id, {_AUDIT}, {columns})
                SELECT api.id, {_of_former(_AUDIT)}, {_of_former(columns)}
                FROM django_providerkit_api_{name} AS former
                JOIN copied ON copied.id = former.source_id
                JOIN django_providerkit_apisource AS api ON api.code = copied.code
                ORDER BY former.id
            """)
        # A key is encrypted in the same way as before. It now belongs to an account.
        cursor.execute(f"""
            INSERT INTO django_providerkit_apiaccount
                (source_id, {_AUDIT}, name, auth_kind, auth_name, encrypted_secret, is_default)
            SELECT api.id, {_of_former(_AUDIT)}, 'Default', former.auth_kind, former.auth_name,
                former.encrypted_secret, TRUE
            FROM django_providerkit_api_apisource AS former
            JOIN copied USING (id)
            JOIN django_providerkit_apisource AS api ON api.code = copied.code
            WHERE former.auth_kind <> 'none' OR former.encrypted_secret <> ''
        """)
        cursor.execute("""
            UPDATE configured_sources_figuresource AS figures SET api_id = api.id
            FROM django_providerkit_api_apisource AS former
            JOIN django_providerkit_apisource AS api ON api.code = former.code
            WHERE former.id = figures.former_api_id
        """)


class Migration(migrations.Migration):
    dependencies = [("configured_sources", "0003_providerkit")]

    operations = [migrations.RunPython(copy_apis, migrations.RunPython.noop)]
