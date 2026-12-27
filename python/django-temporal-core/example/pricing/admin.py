from django.contrib import admin

from .models import Price, Product


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    search_fields = ["name"]


@admin.register(Price)
class PriceAdmin(admin.ModelAdmin):
    """Versions can be added and read; correcting them needs correct() or change()."""

    list_display = [
        "product",
        "amount",
        "valid_possible",
        "valid_certain",
        "known_from",
        "known_to",
    ]
    list_filter = ["product", ("known_to", admin.EmptyFieldListFilter)]
    list_select_related = ["product"]
    ordering = ["product", "-known_from"]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
