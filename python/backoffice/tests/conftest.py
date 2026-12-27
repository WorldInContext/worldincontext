import pytest
from django.utils import timezone
from django_data_bridge.models import PipelineState


@pytest.fixture
def world_loaded(db):
    """As if the borders had been imported, for the pipelines that need them."""
    for code in ("natural-earth", "cliopatria"):
        PipelineState.objects.update_or_create(
            code=code, defaults={"name": code, "published_at": timezone.now()}
        )
