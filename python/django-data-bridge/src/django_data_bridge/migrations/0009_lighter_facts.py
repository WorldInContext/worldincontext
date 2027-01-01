import django.db.models.deletion
from django.db import migrations, models

_COLUMNS = ("pipeline_id", "run_id", "key_digest", "fingerprint", "key", "target")


def _copy(former, current):
    """Copy the facts from one model to the other, in one statement: there are millions."""

    def copy(apps, schema_editor):
        quote = schema_editor.quote_name
        source, target = (
            quote(apps.get_model("django_data_bridge", name)._meta.db_table)
            for name in (former, current)
        )
        columns = ", ".join(map(quote, _COLUMNS))
        # In the order of the primary key, its index is smaller and the facts of a pipeline are
        # next to each other.
        # Only the names of our own tables and columns, quoted.
        statement = (
            f"INSERT INTO {target} ({columns}) SELECT {columns} FROM {source} "  # nosec B608
            f"ORDER BY {quote('pipeline_id')}, {quote('key_digest')}"
        )
        # Not with schema_editor.execute(): MySQL refuses it in a transaction.
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(statement)

    return copy


class Migration(migrations.Migration):
    """Django cannot change a primary key into a composite one, so the table is written again.

    That also gives back its space at once. Until the end, the database holds both tables.
    """

    dependencies = [("django_data_bridge", "0008_translated_names")]

    operations = [
        migrations.CreateModel(
            name="LighterFact",
            fields=[
                (
                    "pk",
                    models.CompositePrimaryKey(
                        "pipeline_id",
                        "key_digest",
                        blank=True,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "pipeline",
                    models.ForeignKey(
                        db_index=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="facts",
                        to="django_data_bridge.pipelinestate",
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        db_comment="Last run that wrote it.",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="django_data_bridge.run",
                    ),
                ),
                (
                    "key_digest",
                    models.UUIDField(
                        db_comment="Start of the SHA-256 of the key: databases compare texts "
                        "differently."
                    ),
                ),
                (
                    "fingerprint",
                    models.UUIDField(db_comment="Start of the SHA-256 of the content."),
                ),
                ("key", models.TextField(db_comment="Identity of the fact in the source.")),
                (
                    "target",
                    models.CharField(
                        blank=True,
                        db_comment="Where the sink wrote the fact.",
                        max_length=200,
                    ),
                ),
            ],
        ),
        migrations.RunPython(
            _copy("RecordedFact", "LighterFact"), _copy("LighterFact", "RecordedFact")
        ),
        migrations.DeleteModel("RecordedFact"),
        migrations.RenameModel("LighterFact", "RecordedFact"),
    ]
