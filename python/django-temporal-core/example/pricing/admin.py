from django.contrib import admin
from django_boosted import AdminBoostModel

from django_temporal_core.admin import StateFilter, VersionedAdmin, related_list_link

from .models import Price, Product, Sales


@admin.register(Product)
class ProductAdmin(AdminBoostModel):
    search_fields = ["name"]
    prices = related_list_link("Prices", "pricing.price", "product")


@admin.register(Price)
class PriceAdmin(VersionedAdmin):
    list_display = ["product", "amount", "period", "state", "known_from", "known_to"]
    list_filter = [StateFilter, "product"]
    list_select_related = ["product"]
    ordering = ["product", "-known_from"]


@admin.register(Sales)
class SalesAdmin(VersionedAdmin):
    list_display = ["product", "units", "period", "state", "known_from", "known_to"]
    list_select_related = ["product"]
    revisions = ["correct", "retract"]  # Another period is another figure.
