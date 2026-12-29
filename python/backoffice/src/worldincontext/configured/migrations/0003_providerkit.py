"""The APIs are now described by ``django_providerkit``, no longer by a package of this repository.

A database made before keeps its APIs: 0004 copies them. A new one has nothing to copy.
"""

import django.db.models.deletion
from django.db import migrations, models


def keep_the_former_link(apps, schema_editor):
    table = "configured_sources_figuresource"
    with schema_editor.connection.cursor() as cursor:
        columns = schema_editor.connection.introspection.get_table_description(cursor, table)
        if "api_id" not in {column.name for column in columns}:
            return
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN former_api_id bigint")
        cursor.execute(f"UPDATE {table} SET former_api_id = api_id")
        cursor.execute(f"ALTER TABLE {table} DROP COLUMN api_id")


class Migration(migrations.Migration):
    dependencies = [
        ("configured_sources", "0002_show_every_indicator"),
        ("django_providerkit", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(keep_the_former_link, migrations.RunPython.noop),
        migrations.AddField(
            model_name="figuresource",
            name="api",
            field=models.OneToOneField(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="figures",
                to="django_providerkit.apisource",
            ),
        ),
    ]
