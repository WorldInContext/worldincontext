from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model

from .models import EmailLink, Preferences, Session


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


class PreferencesInline(admin.StackedInline):
    """What the user chose, on the page of the account. Delete it to go back to the defaults."""

    model = Preferences
    fields = ("appearance", "updated_at")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# The page of the accounts stays that of the project: this only adds a section to it.
if admin.site.is_registered(get_user_model()):
    accounts = admin.site.get_model_admin(get_user_model())
    accounts.inlines = [*accounts.inlines, PreferencesInline]  # type: ignore[misc]

if apps.is_installed("django_boosted"):
    from . import try_queries  # noqa: F401  # adds its page to the administration
