from django.db import models

from django_temporal_core import OnePerPeriod
from django_temporal_core.models import VersionedRecord


class Product(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Price(VersionedRecord):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="prices")
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta(VersionedRecord.Meta):
        verbose_name = "price"

    def __str__(self):
        return f"{self.product}: {self.amount}"


class Sales(VersionedRecord):
    """Units sold over a period. A year and its months can be recorded side by side."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sales")
    units = models.PositiveIntegerField()

    class Meta(VersionedRecord.Meta):
        verbose_name_plural = "sales"
        constraints = [
            *VersionedRecord.Meta.constraints,
            OnePerPeriod(fields=["product"], name="%(app_label)s_%(class)s_one_per_period"),
        ]

    def __str__(self):
        return f"{self.product}: {self.units}"
