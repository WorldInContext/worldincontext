from django.tasks import task

from .engine import execute, start
from .models import Run
from .pipelines import get_pipeline


class RunFailed(Exception):
    """Tells the task backend that the run failed. The run itself says why."""


@task
def run_pipeline(run_id):
    run = execute(Run.objects.select_related("pipeline").get(pk=run_id))
    if run.status == Run.Status.FAILED:
        raise RunFailed(run.error)
    if run.status == Run.Status.SUCCEEDED:
        for code in get_pipeline(run.pipeline.code).followed_by:
            start(code)
