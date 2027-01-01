from django.apps import AppConfig
from django.db.models.signals import post_migrate
from django.utils.translation import gettext_lazy as _


def _record_pipelines(using, **kwargs):
    from .models import PipelineState
    from .pipelines import get_pipelines

    for pipeline in get_pipelines().values():
        PipelineState.objects.using(using).get_or_create(
            code=pipeline.code, defaults={"name": pipeline.name}
        )


class DataBridgeConfig(AppConfig):
    name = "django_data_bridge"
    verbose_name = _("Data imports")
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import checks  # noqa: F401 - registers the checks

        post_migrate.connect(_record_pipelines, sender=self)
