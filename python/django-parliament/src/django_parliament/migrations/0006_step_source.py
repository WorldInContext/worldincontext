import django.db.models.deletion
from django.db import migrations, models


def follow_the_text(apps, schema_editor):
    """Until now, every step came from the source of its text."""
    text = apps.get_model("django_parliament", "Text")
    source = text.objects.filter(pk=models.OuterRef("text_id")).values("source_id")[:1]
    steps = apps.get_model("django_parliament", "TextStep").objects.using(
        schema_editor.connection.alias
    )
    steps.update(source_id=models.Subquery(source))


def _source(**options):
    return models.ForeignKey(
        on_delete=django.db.models.deletion.PROTECT,
        related_name="+",
        to="django_temporal_core.source",
        **options,
    )


class Migration(migrations.Migration):
    # PostgreSQL refuses to change a table that has just been filled in the same transaction.
    atomic = False

    dependencies = [
        ("django_parliament", "0005_laws"),
    ]

    operations = [
        migrations.AddField("textstep", "source", _source(null=True)),
        migrations.RunPython(follow_the_text, migrations.RunPython.noop),
        migrations.AlterField("textstep", "source", _source()),
    ]
