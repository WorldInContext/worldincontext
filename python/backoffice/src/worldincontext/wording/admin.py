from django.contrib import admin

from .models import Translation


@admin.register(Translation)
class TranslationAdmin(admin.ModelAdmin):
    """The next update of the product leaves what is written here as it is."""

    list_display = ["text", "translation", "language", "is_custom"]
    list_filter = ["language", "is_custom"]
    search_fields = ["text", "translation"]

    def get_readonly_fields(self, request, obj=None):
        return ["language", "text", "is_custom"] if obj else []

    def save_model(self, request, obj, form, change):
        obj.is_custom = True
        super().save_model(request, obj, form, change)
