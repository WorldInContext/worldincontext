"""The indicators written in code get a theme in the databases that already show them."""

from django.db import migrations

THEMES = {
    "Population": ["population"],
    "Économie et niveau de vie": ["gdp"],
    "Argent public": ["public-spending", "taxes"],
    "Climat": [
        "temperature", "precipitation", "relative-humidity", "wind-speed", "hot-days",
        "frost-days", "heaviest-rain", "longest-dry-spell", "projected-sea-level",
        "projected-warming", "projected-hot-days", "projected-precipitation",
        "projected-heaviest-rain", "river-flood-area", "coastal-flood-area",
        "projected-coastal-flood-area",
    ],
    "Santé": [
        "covid-19-cases", "covid-19-deaths", "influenza-cases", "tuberculosis-incidence",
        "hiv-incidence", "malaria-incidence", "life-expectancy",
    ],
}  # fmt: skip


def add_themes(apps, schema_editor):
    displays = apps.get_model("django_indicators", "IndicatorDisplay").objects.using(
        schema_editor.connection.alias
    )
    for theme, codes in THEMES.items():
        displays.filter(indicator__code__in=codes, theme="").update(theme=theme)


class Migration(migrations.Migration):
    dependencies = [
        ("configured_sources", "0006_expected_everywhere"),
        ("django_indicators", "0006_display_theme"),
    ]

    operations = [migrations.RunPython(add_themes, migrations.RunPython.noop)]
