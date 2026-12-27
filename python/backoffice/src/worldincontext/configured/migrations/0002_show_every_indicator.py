"""The figures of a source belong to its indicator, and population is one among others."""

from django.db import migrations


def show_population(apps, schema_editor):
    """Population is published from the start. Everything else waits for an administrator."""

    def model(name):
        return apps.get_model("django_indicators", name).objects.using(
            schema_editor.connection.alias
        )

    population, _ = model("IndicatorDefinition").get_or_create(
        code="population", defaults={"name": "Population"}
    )
    person, _ = model("Unit").get_or_create(code="person", defaults={"name": "personnes"})
    # The former name was never shown to the readers.
    model("Unit").filter(code="person", name="Persons").update(name="personnes")
    model("IndicatorDisplay").get_or_create(
        indicator=population,
        defaults={
            "unit": person,
            "is_published": True,
            "position": 0,
            # Computed limits would put all the large countries together.
            "scale": "manual",
            "limits": "1000000 5000000 20000000 50000000 100000000 500000000",
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("configured_sources", "0001_initial"),
        ("django_indicators", "0004_indicator_display"),
    ]

    operations = [
        migrations.RemoveField(model_name="figuresource", name="domain"),
        migrations.RunPython(show_population, migrations.RunPython.noop),
    ]
