from django.tasks import task

from .engine import execute, hand_over
from .models import Run


class RunFailed(Exception):
    """Tells the task backend that the run failed. The run itself says why."""


@task
def run_pipeline(run_id):
    run = Run.objects.select_related("pipeline", "batch").get(pk=run_id)
    if run.status != Run.Status.QUEUED:  # A task queue may deliver the same task twice.
        return
    execute(run)
    if run.batch:  # A failure does not stop the others: they have their last valid data.
        hand_over(run.batch)
    if run.status == Run.Status.FAILED:
        raise RunFailed(run.error)
