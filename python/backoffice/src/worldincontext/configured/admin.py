from data_bridge import Rejection
from django.contrib import admin
from django.urls import reverse
from django_boosted import admin_boost_link
from django_data_bridge.models import PipelineState
from django_providerkit_api.admin import ApiSourceAdmin
from django_providerkit_api.models import ApiSource

from .figures import ConfiguredFigures
from .models import FigureSource


class FigureSourceInline(admin.StackedInline):
    model = FigureSource
    fields = [
        "is_active", ("indicator", "unit"), ("period", "code_scheme"),
        ("authority", "support"), "official_for", "refresh_days",
    ]  # fmt: skip


admin.site.unregister(ApiSource)


@admin.register(ApiSource)
class ConfiguredSourceAdmin(ApiSourceAdmin):
    """One page for the whole source: the API, and what its figures are."""

    list_display = [*ApiSourceAdmin.list_display, "is_active"]
    list_select_related = ["figures"]
    inlines = [*ApiSourceAdmin.inlines, FigureSourceInline]

    @admin.display(description="active", boolean=True)
    def is_active(self, obj):
        return hasattr(obj, "figures") and obj.figures.is_active

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # The name or the code may have changed without the rest.
        source = FigureSource.objects.filter(api=form.instance, is_active=True).first()
        if source:
            source.save()

    def export_source(self, source):
        figures = source.figures.export() if hasattr(source, "figures") else None
        return super().export_source(source) | ({"figures": figures} if figures else {})

    def load_source(self, data):
        if isinstance(data, dict) and "figures" in data:
            return FigureSource.load(data).api
        return super().load_source(data)

    def explain_trial(self, source, items):
        """The territory and the period that each record would be attached to."""
        if not hasattr(source, "figures"):
            return super().explain_trial(source, items)
        pipeline, explained = ConfiguredFigures(source.figures), []
        for item in items:
            # A record can give two facts: an unknown country is also said once for all of them.
            facts = list(pipeline.facts([item], None))
            reasons = [fact.reason for fact in facts if isinstance(fact, Rejection)]
            found = [fact.payload for fact in facts if not isinstance(fact, Rejection)]
            explained.append(
                {
                    "→ territory": found[0].label if found else None,
                    "→ valid": str(found[0].valid) if found else None,
                    "problem": "; ".join(reasons),
                }
            )
        return explained

    @admin_boost_link("Display", permission="django_indicators.change_indicatordefinition")
    def display_link(self, request, obj):
        """The page of the indicator, to publish it and choose how it is shown."""
        if not hasattr(obj, "figures"):
            return None
        name = "admin:django_indicators_indicatordefinition_change"
        return reverse(name, args=[obj.figures.indicator_id], current_app=self.admin_site.name)

    @admin_boost_link("Import", permission="django_data_bridge.run_pipeline")
    def import_link(self, request, obj):
        """The page of the import, with its button and its runs."""
        state = PipelineState.objects.filter(code=obj.code).first()
        if state is None or not self.is_active(obj):
            return None
        name = "admin:django_data_bridge_pipelinestate_change"
        return reverse(name, args=[state.pk], current_app=self.admin_site.name)
