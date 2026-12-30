"""The databases that already show them follow the new places, unless an administrator chose one."""

from django.db import migrations


def move(apps, schema_editor):
    alias = schema_editor.connection.alias
    displays = apps.get_model("django_indicators", "IndicatorDisplay").objects.using(alias)
    displays.filter(indicator__code="internet-users", theme="Économie et niveau de vie").update(
        theme="Transports et réseaux", position=166
    )
    kinds = apps.get_model("django_links", "Kind").objects.using(alias)
    kinds.filter(code="aid", theme="Argent").update(theme="Aide")


class Migration(migrations.Migration):
    dependencies = [
        ("configured_sources", "0007_themes"),
        ("django_indicators", "0006_display_theme"),
        ("django_links", "0001_initial"),
    ]

    operations = [migrations.RunPython(move, migrations.RunPython.noop)]
