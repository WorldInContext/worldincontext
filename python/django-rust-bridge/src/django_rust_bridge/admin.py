from django.contrib import admin

from .models import Session


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    """See who is signed in to the API, and delete a session to sign it out."""

    list_display = ["user", "created_at", "refreshed_at", "expires_at"]
    list_select_related = ["user"]
    fields = list_display

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
