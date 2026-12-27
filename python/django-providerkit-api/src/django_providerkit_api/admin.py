from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.urls import reverse
from django_boosted import AdminBoostModel, admin_boost_view
from providerkit_api import ApiError, DescriptionError, Problem, ReadError

from .models import ApiField, ApiParameter, ApiRule, ApiSource
from .secrets import SecretError, site_of


class ApiSourceForm(forms.ModelForm):
    secret = forms.CharField(
        label="Key",
        required=False,
        strip=True,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    forget_secret = forms.BooleanField(label="Forget the key", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "secret" in self.fields:  # Not for someone who can only look.
            self.fields["secret"].help_text = (
                "A key is recorded. It is never shown: leave this empty to keep it."
                if self.instance.has_secret
                else "Kept encrypted and never shown again. For a user name and a password, type "
                "name:password."
            )
        self.former_url = self.instance.url

    def clean(self):
        data = super().clean()
        moved = site_of(self.former_url or "") != site_of(data.get("url") or "")
        typed, forgotten = data.get("secret"), data.get("forget_secret")
        if self.instance.has_secret and moved and not typed and not forgotten:
            self.add_error("secret", "The site has changed: type the key again, or forget it.")
        if typed and data.get("auth_kind") == ApiSource.Authentication.NONE:
            self.add_error("auth_kind", "Choose how to send the key.")
        return data

    def save(self, commit=True):
        if self.cleaned_data.get("secret"):
            self.instance.set_secret(self.cleaned_data["secret"])
        elif self.cleaned_data.get("forget_secret"):
            self.instance.set_secret("")
        return super().save(commit)


class ApiFieldForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = getattr(settings, "PROVIDERKIT_API_FIELDS", None)
        if names and "name" in self.fields:
            present = self.instance.name
            others = [(present, present)] if present and present not in names else []
            self.fields["name"] = forms.ChoiceField(choices=[("", "---"), *names.items(), *others])


class ParameterInline(admin.TabularInline):
    model = ApiParameter
    fields = ["kind", "name", "value"]
    extra = 0


class FieldInline(admin.TabularInline):
    model = ApiField
    form = ApiFieldForm
    fields = [
        "name", "path", "constant", "type", "choices", "date_format", "decimal_mark",
        "multiplier", "decimals", "required",
    ]  # fmt: skip
    extra = 0
    formfield_overrides = {
        ApiField._meta.get_field("choices").__class__: {
            "widget": forms.Textarea(attrs={"rows": 2, "cols": 24})
        }
    }


class RuleInline(admin.TabularInline):
    model = ApiRule
    fields = ["path", "test", "value", "otherwise"]
    extra = 0


class DescriptionForm(forms.Form):
    description = forms.JSONField(
        widget=forms.Textarea(attrs={"rows": 24, "cols": 100}),
        help_text="What “Export” gives. A source with the same name is replaced and keeps its key.",
    )


@admin.register(ApiSource)
class ApiSourceAdmin(AdminBoostModel):
    form = ApiSourceForm
    list_display = ["display_name", "code", "publisher", "license", "format", "updated_at"]
    list_filter = ["format", "auth_kind"]
    search_fields = ["code", "display_name", "publisher", "url"]
    inlines = [ParameterInline, FieldInline, RuleInline]
    fieldsets = [
        (None, {"fields": [
            "code", "display_name", "publisher", "license", "license_url", "citation", "site_url",
            "documentation_url",
        ]}),
        ("Request", {"fields": ["url", "format", ("delimiter", "encoding"), "records", "pause"]}),
        ("Key", {"fields": ["auth_kind", "auth_name", "secret", "forget_secret"]}),
        ("Pages", {"fields": [
            "pagination_kind", "pagination_param", "pagination_start",
            ("pagination_size_param", "pagination_size"), "pagination_path", "pagination_total",
        ]}),
    ]  # fmt: skip

    def get_readonly_fields(self, request, obj=None):
        # What was recorded from the source refers to it by its code.
        return ["code"] if obj else []

    def export_source(self, source):
        """What “Export” gives. To override with ``load_source`` to add the project's own part."""
        return source.export()

    def load_source(self, data):
        return ApiSource.load(data)

    def explain_trial(self, source, items):
        """What the project makes of the records: one dictionary per item. To override.

        Each entry is a column, except ``problem``, which says why the record cannot be used.
        """
        return [{} for item in items]

    @admin_boost_view(
        "message",
        "Try",
        requires_object=True,
        permission="change",
        template_name="providerkit_api/trial.html",
    )
    def try_view(self, request, obj):
        """Ask for the first answer and show its records. Nothing is recorded."""
        try:
            trial = obj.get_provider().try_out()
        except (ApiError, DescriptionError, ReadError, SecretError) as error:
            return {"error": str(error)}
        columns = list(obj.fields.values_list("name", flat=True))
        rows, extras = [], self.explain_trial(obj, trial.items)
        more = list(dict.fromkeys(name for extra in extras for name in extra if name != "problem"))
        for item, extra in zip(trial.items, extras, strict=True):
            rows.append(
                {
                    "number": item.number,
                    "cells": [item.values.get(name) for name in columns]
                    + [extra.get(name) for name in more],
                    "problem": item.reason if isinstance(item, Problem) else extra.get("problem"),
                }
            )
        return {
            "columns": columns + more,
            "rows": rows,
            "found": trial.found,
            "skipped": trial.skipped,
            "paths": trial.paths,
            "paged": obj.pagination_kind != ApiSource.Pagination.NONE,
        }

    @admin_boost_view("json", "Export", requires_object=True, dropdown=True)
    def export_view(self, request, obj):
        return JsonResponse(
            self.export_source(obj), json_dumps_params={"indent": 2, "ensure_ascii": False}
        )

    @admin_boost_view("adminform", "Add from a description", permission="add")
    def load_view(self, request, form=None):
        if form is None:
            return {"form": DescriptionForm()}
        data = form.cleaned_data["description"]
        known = isinstance(data, dict) and ApiSource.objects.filter(code=data.get("name")).first()
        if known and not self.has_change_permission(request, known):
            form.add_error(None, "You cannot replace this source.")
            return {"form": form}
        try:
            source = self.load_source(data)
        except (TypeError, ValidationError) as error:
            form.add_error("description", getattr(error, "messages", None) or str(error))
            return {"form": form}
        messages.success(request, f"{source}: recorded. Try it before using it.")
        name = "admin:django_providerkit_api_apisource_change"
        return {"redirect_url": reverse(name, args=[source.pk], current_app=self.admin_site.name)}
