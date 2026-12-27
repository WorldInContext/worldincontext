from django.core import checks

from .pipelines import get_pipelines


@checks.register
def check_pipelines(app_configs, **kwargs):
    try:
        pipelines = get_pipelines()
    except (AttributeError, ImportError, TypeError, ValueError) as error:
        return [checks.Error(f"DATA_BRIDGE_PIPELINES: {error}", id="data_bridge.E001")]
    return [
        checks.Error(
            f"The pipeline '{pipeline.code}' is followed by '{code}', which is not in "
            "DATA_BRIDGE_PIPELINES.",
            id="data_bridge.E002",
        )
        for pipeline in pipelines.values()
        for code in pipeline.followed_by
        if code not in pipelines
    ]
