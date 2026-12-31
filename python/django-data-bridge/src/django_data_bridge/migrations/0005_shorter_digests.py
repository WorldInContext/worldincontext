import django.db.models.deletion
from django.db import migrations, models
from django.db.models.functions import Substr

_KEY = "Start of the SHA-256 of the key: databases compare texts differently."
_CONTENT = "Start of the SHA-256 of the content."


def shorten(apps, schema_editor):
    """Keep the first 128 bits of the digests, so that nothing has to be imported again."""
    model = apps.get_model("django_data_bridge", "RecordedFact")
    if schema_editor.connection.vendor == "postgresql":
        # One statement writes the table and its indexes only once.
        table = schema_editor.quote_name(model._meta.db_table)
        schema_editor.execute(
            f"ALTER TABLE {table} "
            "ALTER COLUMN key_digest TYPE uuid USING left(key_digest, 32)::uuid, "
            "ALTER COLUMN fingerprint TYPE uuid USING left(fingerprint, 32)::uuid"
        )
        return
    model.objects.update(
        key_digest=Substr("key_digest", 1, 32), fingerprint=Substr("fingerprint", 1, 32)
    )


class AlterDigest(migrations.AlterField):
    """On PostgreSQL, the column already has its type."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor != "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)
            return
        model = to_state.apps.get_model(app_label, self.model_name)
        schema_editor.execute(
            schema_editor.sql_alter_column_comment
            % {
                "table": schema_editor.quote_name(model._meta.db_table),
                "column": schema_editor.quote_name(self.name),
                "comment": schema_editor.quote_value(self.field.db_comment),
            }
        )


class Migration(migrations.Migration):
    dependencies = [("django_data_bridge", "0004_causes_and_progress")]

    operations = [
        migrations.RunPython(shorten),
        AlterDigest("recordedfact", "key_digest", models.UUIDField(db_comment=_KEY)),
        AlterDigest("recordedfact", "fingerprint", models.UUIDField(db_comment=_CONTENT)),
        migrations.AlterField(
            "recordedfact",
            "pipeline",
            models.ForeignKey(
                db_index=False,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="facts",
                to="django_data_bridge.pipelinestate",
            ),
        ),
    ]
