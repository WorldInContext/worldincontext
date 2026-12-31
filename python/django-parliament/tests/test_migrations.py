from datetime import date

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_the_steps_already_recorded_get_the_source_of_their_text():
    def migrate(name):
        executor = MigrationExecutor(connection)
        executor.migrate([("django_parliament", name)])
        return (
            MigrationExecutor(connection)
            .loader.project_state([("django_parliament", name)])
            .apps.get_model
        )

    get_model = migrate("0005_laws")
    source = get_model("django_temporal_core", "Source").objects.create(code="s", name="S")
    chamber = get_model("django_parliament", "Chamber").objects.create(code="c", name="C")
    text = get_model("django_parliament", "Text").objects.create(
        chamber=chamber, source=source, code="t", title="T"
    )
    get_model("django_parliament", "TextStep").objects.create(
        text=text, position=1, happened_on=date(2020, 1, 1), title="Introduced"
    )
    get_model = migrate("0006_step_source")
    assert get_model("django_parliament", "TextStep").objects.get().source_id == source.pk
