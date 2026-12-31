from django.db import models
from django.db.models import Count, F, Sum


class SupplierQuerySet(models.QuerySet):
    def with_totals(self):
        return self.annotate(parts=Count("part"), quantity=Sum("part__quantity"))


class Supplier(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True, db_comment="Private: no query reads it.")

    objects = SupplierQuerySet.as_manager()

    def __str__(self):
        return self.name


class PartQuerySet(models.QuerySet):
    def in_stock(self, at_least=1):
        return self.filter(quantity__gte=at_least)

    def search(self, at_least, text=None):
        """The same method serves the back office, and the API once exported."""
        parts = self.in_stock(at_least).annotate(supplier_name=F("supplier__name"))
        if text is not None:
            parts = parts.filter(code__icontains=text)
        return parts


class Part(models.Model):
    code = models.CharField(max_length=20, unique=True)
    quantity = models.IntegerField(null=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)

    objects = PartQuerySet.as_manager()

    def __str__(self):
        return self.code
