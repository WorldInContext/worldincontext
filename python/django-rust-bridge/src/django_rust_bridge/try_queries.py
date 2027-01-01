"""A page of the administration to try the queries that a manager describes, with django-boosted."""

from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _
from django_boosted import admin_boost_global_view

from .queries import ManifestError, manager_queries

FORM_FIELDS = {
    "text": forms.CharField,
    "integer": forms.IntegerField,
    "date": forms.DateField,
    "timestamp": forms.DateTimeField,
    "uuid": forms.UUIDField,
}


def catalogs():
    return getattr(settings, "RUST_BRIDGE_CATALOGS", [])


def is_allowed(request):
    """A query can read any table: only a superuser may run them all."""
    return bool(catalogs()) and request.user.is_active and request.user.is_superuser


def build_form(query, data):
    form = forms.Form(data, prefix="p")  # a parameter can have the name of another field
    for parameter in query.parameters:
        options = {"empty_value": None, "strip": False} if parameter["type"] == "text" else {}
        form.fields[parameter["name"]] = FORM_FIELDS[parameter["type"]](
            label=parameter["name"], required=parameter.get("required", True), **options
        )
    return form


@admin_boost_global_view(
    "form",
    _("Try the queries of the API"),
    template_name="django_rust_bridge/try_queries.html",
    permission=is_allowed,
)
def try_queries(request):
    """Django runs the method of the manager itself, and not the SQL that was exported."""
    try:
        queries = {query.id: query for path in catalogs() for query in manager_queries(path)}
        query = queries.get(request.GET.get("query"))
        context = {"queries": queries.values(), "query": query}
        if query is None:
            return context
        form = build_form(query, request.GET if "run" in request.GET else None)
        context["form"] = form
        if form.is_valid():
            rows = list(query.queryset(form.cleaned_data)[: query.max_rows + 1])
            context["is_too_long"] = len(rows) > query.max_rows
            context["rows"] = [
                [row[name] for name in query.output] for row in rows[: query.max_rows]
            ]
        return context
    except (OSError, ManifestError) as error:
        return {"error": error}
