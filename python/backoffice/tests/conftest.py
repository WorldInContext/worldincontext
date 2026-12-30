import pytest
from django.utils import timezone
from django_data_bridge.models import PipelineState

from worldincontext.progress import pipelines
from worldincontext.progress.collect import known_topics


@pytest.fixture
def world_loaded(db):
    """As if the borders had been imported, for the pipelines that need them."""
    for code in ("natural-earth", "cliopatria"):
        PipelineState.objects.update_or_create(
            code=code, defaults={"name": code, "published_at": timezone.now()}
        )


@pytest.fixture(autouse=True)
def quick_progress(request, monkeypatch):
    """The progress ends every import. Only its own tests need all the topics to come: preparing
    every pipeline takes more than a second."""
    if request.module.__name__ != "test_progress":
        monkeypatch.setattr(pipelines, "declared", known_topics)
