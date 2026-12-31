from uuid import UUID

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from django_data_bridge.models import RecordedFact

APP = "django_data_bridge"


@pytest.mark.django_db(transaction=True)
def test_facts_recorded_with_long_digests_are_still_known():
    executor = MigrationExecutor(connection)
    # The former digests cannot be found again from the short ones: the table starts empty.
    former = executor.loader.project_state([(APP, "0004_causes_and_progress")]).apps
    model, current = former.get_model(APP, "RecordedFact"), RecordedFact
    with connection.schema_editor() as editor:
        editor.delete_model(current)
        editor.create_model(model)
    state = former.get_model(APP, "PipelineState").objects.create(code="old", name="Old")
    run = former.get_model(APP, "Run").objects.create(pipeline=state)
    model.objects.create(
        pipeline=state, run=run, key="bolt", key_digest="ab" * 32, fingerprint="cd" * 32
    )
    executor.recorder.record_unapplied(APP, "0005_shorter_digests")

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())

    fact = RecordedFact.objects.get(key_digest=UUID("ab" * 16))
    assert (fact.key, fact.fingerprint) == ("bolt", UUID("cd" * 16))
