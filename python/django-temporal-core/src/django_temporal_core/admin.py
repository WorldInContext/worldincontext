"""Admin classes for audited and versioned models, built on django-boosted."""

from collections.abc import Sequence

from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets, quote
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from django.utils.translation import override
from django_boosted import AdminBoostModel, admin_boost_link, admin_boost_view

from .exceptions import TemporalError
from .models import Place, Source


def related_list_link(label, model, field, **options):
    """A button from an object to the rows of ``model`` ("app.model") whose ``field`` is it."""
    app_label, model_name = model.lower().split(".")

    @admin_boost_link(label, permission=f"{app_label}.view_{model_name}", **options)
    def link(self, request, obj):
        url = reverse(
            f"admin:{app_label}_{model_name}_changelist", current_app=self.admin_site.name
        )
        return f"{url}?{field}__id__exact={obj.pk}"

    return link


def _user_link(value):
    url = getattr(value, "admin_url", None)
    return format_html('<a href="{}">{}</a>', url, value) if url else value or "-"


class AuditedAdmin(AdminBoostModel):
    """Shows who wrote a row and when, below its other fields."""

    audit_fields = ("created_by_link", "created_at", "updated_by_link", "updated_at")

    @admin.display(description=_("created by"))
    def created_by_link(self, obj):
        return _user_link(obj.created_by)

    @admin.display(description=_("updated by"))
    def updated_by_link(self, obj):
        return _user_link(obj.updated_by)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*fields, *self.audit_fields] if obj else fields

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        return [name for name in fields if name not in self.audit_fields]

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None:
            return fieldsets
        pairs = [self.audit_fields[:2], self.audit_fields[2:]]
        return [*fieldsets, (_("Audit"), {"fields": pairs})]


class ReferenceAdmin(AuditedAdmin):
    """Labels can be edited; the identifiers other rows and programs rely on cannot."""

    identity = ["code"]

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*self.identity, *fields] if obj else fields


class SharedAdmin(ReferenceAdmin):
    """For a table that several packages refer to: shows which rows do."""

    def get_object(self, request, *args, **kwargs):
        obj = super().get_object(request, *args, **kwargs)
        if obj:
            obj.reader = request.user  # For ``records``, which does not receive the request.
        return obj

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*fields, "records"] if obj else fields

    @admin.display(description=_("used by"))
    def records(self, obj):
        """A link to the rows of each model that refer to this one."""
        links = []
        for relation in obj._meta.get_fields(include_hidden=True):
            model = relation.related_model if relation.one_to_many else None
            if model is None or not self.admin_site.is_registered(model):
                continue
            name = f"{model._meta.app_label}_{model._meta.model_name}"
            if not obj.reader.has_perm(f"{model._meta.app_label}.view_{model._meta.model_name}"):
                continue
            field = relation.field.name
            if model._base_manager.filter(**{field: obj}).exists():
                url = reverse(f"admin:{name}_changelist", current_app=self.admin_site.name)
                label = capfirst(model._meta.verbose_name_plural)
                links.append((f"{url}?{field}__id__exact={obj.pk}", label))
        return format_html_join(", ", '<a href="{}">{}</a>', links) or "-"


@admin.register(Source)
class SourceAdmin(SharedAdmin):
    list_display = ["code", "name", "publisher", "is_published"]
    list_filter = ["is_published"]
    search_fields = ["code", "name"]


@admin.register(Place)
class PlaceAdmin(SharedAdmin):
    identity = ["scheme", "code"]
    list_display = ["name", "scheme", "code", "level", "area_km2", "is_located"]
    list_filter = ["scheme", "level", ("latitude", admin.EmptyFieldListFilter)]
    search_fields = ["name", "code"]
    show_full_result_count = False  # There can be many.

    # Some facts, such as events, refer to places from JSON, which the database cannot protect.
    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=_("on the map"), boolean=True)
    def is_located(self, obj):
        return obj.latitude is not None


class StateFilter(admin.SimpleListFilter):
    title = _("state")
    parameter_name = "state"

    def lookups(self, request, model_admin):
        return [("current", _("Current")), ("past", _("Replaced or retracted"))]

    def queryset(self, request, queryset):
        if self.value() in ("current", "past"):
            return queryset.filter(known_to__isnull=self.value() == "current")
        return queryset


def _checked_by_the_view(request):
    """The permission depends on the model and the version, which django-boosted omits here."""
    return True


class VersionedAdmin(AuditedAdmin):
    """Reads the versions of a ``VersionedRecord`` and revises them without editing any.

    Correcting or changing a fact requires the "add" and "change" permissions, since it
    records a version and closes another. Retracting it requires "change".
    """

    #: Revisions offered. Leave out "change" when facts cannot change in the world.
    revisions: Sequence[str] = ("correct", "change", "retract")
    list_filter: list = [StateFilter]

    @admin.display(description=_("valid"), ordering="valid_from_earliest")
    def period(self, obj):
        return format_html('<span style="white-space: nowrap">{}</span>', obj.valid)

    @admin.display(description=_("state"), ordering="known_to")
    def state(self, obj):
        if obj.known_to is None:
            return self.format_label(_("Current"), "success", size="small")
        return self.format_label(_("Past"), "secondary", size="small")

    def has_change_permission(self, request, obj=None):
        return False  # The usual form would overwrite a version.

    def has_delete_permission(self, request, obj=None):
        return False

    def has_revise_permission(self, request, revision, obj=None):
        return (
            revision in self.revisions
            and super().has_change_permission(request, obj)
            and (revision == "retract" or self.has_add_permission(request))
        )

    def _url(self, name, obj):
        name = f"admin:{self.opts.app_label}_{self.opts.model_name}_{name}"
        return reverse(name, args=[quote(obj.pk)], current_app=self.admin_site.name)

    def _revision_link(self, request, obj, revision, view):
        if obj.known_to is None and self.has_revise_permission(request, revision, obj):
            return self._url(view, obj)
        return None

    @admin_boost_link(_("Correct"))
    def correct_link(self, request, obj):
        return self._revision_link(request, obj, "correct", "record_correction")

    @admin_boost_link(_("Record a change"))
    def change_link(self, request, obj):
        return self._revision_link(request, obj, "change", "record_change")

    @admin_boost_link(_("Retract"))
    def retract_link(self, request, obj):
        return self._revision_link(request, obj, "retract", "record_retraction")

    @admin_boost_view("list", _("Versions"), requires_object=True)
    def versions_view(self, request, obj):
        versions = self.get_queryset(request).filter(record_id=obj.record_id)
        if related := self.get_list_select_related(request):
            versions = versions.select_related(*([] if related is True else related))
        columns = [name for name in self.get_list_display(request) if name != "created_by_link"]
        return {
            "queryset": versions.order_by("-known_from", "-pk"),
            "list_display": [*columns, "created_by_link", "updated_by_link"],
            "title": _("Versions of %(obj)s") % {"obj": obj},
        }

    def _refuse(self, request, obj, revision):
        """The response to a revision that cannot start, or None."""
        if not self.has_revise_permission(request, revision, obj):
            raise PermissionDenied
        if obj.known_to is None:
            return None
        messages.error(request, _("This version is no longer the current one."))
        return HttpResponseRedirect(self._url("versions_view", obj))

    def _done(self, request, obj, message):
        with override(None):  # The history is for everyone: it stays in English.
            self.log_change(request, obj, str(message))
        messages.success(request, message)
        return HttpResponseRedirect(self._url("change", obj))

    def _revise(self, request, obj, revision, form, done, *, hidden=(), blank=(), **context):
        if refusal := self._refuse(request, obj, revision):
            return refusal
        if form is None:
            fields = flatten_fieldsets(self.get_fieldsets(request))
            form_class = self.get_form(request, fields=[f for f in fields if f not in hidden])
            # Bound to the version, so that validation does not see it as a rival of itself.
            form = form_class(instance=obj, initial=dict.fromkeys(blank))
            return {"form": form, "has_change_permission": True, **context}
        columns = {field.name for field in self.opts.concrete_fields}
        changes = {
            name: value
            for name, value in form.cleaned_data.items()
            if name in columns and name not in self.model._MANAGED_FIELDS
        }
        # Validation has written the form's values into obj: start again from the stored version.
        version = self.model._base_manager.get(pk=obj.pk)
        try:
            if revision == "change":
                version = version.change(on=form.instance.valid.start, **changes)
            else:
                version = version.correct(valid=form.instance.valid, **changes)
        except ValidationError as error:
            form.add_error(None, error.messages)
        except (TemporalError, IntegrityError, ValueError) as error:
            form.add_error(None, str(error))
        else:
            return self._done(request, version, done)
        return {"form": form, "has_change_permission": True, **context}

    @admin_boost_view("adminform", _("Correct"), permission=_checked_by_the_view, hidden=True)
    def record_correction(self, request, obj, form=None):
        return self._revise(
            request,
            obj,
            "correct",
            form,
            _("Correction recorded."),
            blank=["published_on"],
            title=_("Correct what was recorded"),
            subtitle=_("What was recorded is wrong or incomplete. It stays in the history."),
            save_label=_("Record the correction"),
        )

    @admin_boost_view(
        "adminform", _("Record a change"), permission=_checked_by_the_view, hidden=True
    )
    def record_change(self, request, obj, form=None):
        return self._revise(
            request,
            obj,
            "change",
            form,
            _("Change recorded."),
            hidden=["valid_to_earliest", "valid_to_latest", "valid_to_precision"],
            blank=[
                "published_on",
                "valid_from_earliest",
                "valid_from_latest",
                "valid_from_precision",
            ],
            title=_("Record a change in the world"),
            subtitle=_("Give the new values and when they start. The current ones end that day."),
            save_label=_("Record the change"),
        )

    @admin_boost_view(
        "confirm", _("Retract"), permission=_checked_by_the_view, requires_object=True, hidden=True
    )
    def record_retraction(self, request, obj, confirmed=False):
        if refusal := self._refuse(request, obj, "retract"):
            return refusal
        if not confirmed:
            return {
                "confirm": _(
                    "Stop holding “%(obj)s” to be true, without replacing it? It stays in the "
                    "history."
                )
                % {"obj": obj},
                "choices": [_("Retract"), _("Cancel")],
                "confirm_class": "danger",
            }
        try:
            obj.retract()
        except TemporalError as error:  # Someone else has just revised it.
            messages.error(request, str(error))
            return HttpResponseRedirect(self._url("versions_view", obj))
        return self._done(request, obj, _("Version retracted."))
