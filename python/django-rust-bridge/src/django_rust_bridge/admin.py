from django.contrib import admin

from .models import EmailLink, Session


class ReadOnlyAdmin(admin.ModelAdmin):
    """The API writes these rows: here they are only seen, or deleted."""

    list_select_related = ["user"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Session)
class SessionAdmin(ReadOnlyAdmin):
    """See who is signed in to the API, and delete a session to sign it out."""

    list_display = ("user", "created_at", "refreshed_at", "expires_at")
    fields = list_display


@admin.register(EmailLink)
class EmailLinkAdmin(ReadOnlyAdmin):
    """See which links were sent, and delete one so that it no longer works."""

    list_display = ("email", "kind", "user", "created_at", "expires_at", "used_at")
    list_filter = ["kind"]
    fields = list_display
