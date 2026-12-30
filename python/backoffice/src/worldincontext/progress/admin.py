from django.contrib import admin
from django.db.models import Count, Max

from .models import Topic


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    """What readers see in the progress. Add a topic here to announce it before it has data."""

    list_display = [
        "name", "line", "sector", "is_published", "is_expected", "recent_days",
        "countries", "last_day",
    ]  # fmt: skip
    list_editable = ["is_published", "is_expected", "recent_days"]
    list_filter = ["is_published", "is_expected", "line", "sector"]
    search_fields = ["code", "name", "sector"]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                countries=Count("entries__territory_key", distinct=True),
                last=Max("entries__last_day"),
            )
        )

    def get_readonly_fields(self, request, obj=None):
        # The next import would write them again.
        return ["code", "name", "sector", "line", "position"] if obj and obj.is_computed else []

    def has_delete_permission(self, request, obj=None):
        # An import would not know that a computed topic is gone: unpublish it instead.
        return obj is not None and not obj.is_computed

    @admin.display(ordering="countries")
    def countries(self, obj):
        return obj.countries

    @admin.display(ordering="last")
    def last_day(self, obj):
        return obj.last
