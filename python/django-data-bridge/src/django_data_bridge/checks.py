from graphlib import CycleError

from django.core import checks

from .pipelines import get_pipelines, in_order


@checks.register
def check_pipelines(app_configs, **kwargs):
    try:
        pipelines = get_pipelines()
    except (AttributeError, ImportError, TypeError, ValueError) as error:
        return [checks.Error(f"DATA_BRIDGE_PIPELINES: {error}", id="data_bridge.E001")]
    errors = [
        checks.Error(
            f"The pipeline '{pipeline.code}' refers to '{code}', which is not in "
            "DATA_BRIDGE_PIPELINES.",
            id="data_bridge.E002",
        )
        for pipeline in pipelines.values()
        for code in (*pipeline.followed_by, *pipeline.needs, *pipeline.after)
        if code not in pipelines
    ]
    if errors:
        return errors
    try:
        in_order(pipelines)
    except CycleError as error:
        cycle = " -> ".join(error.args[1])
        return [checks.Error(f"Pipelines that wait for each other: {cycle}", id="data_bridge.E003")]
    return []
