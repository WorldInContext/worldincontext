from django.db import models


class Part(models.Model):
    """A part sold by a supplier. Nothing to do with borders: the engine does not care."""

    reference = models.CharField(max_length=50, unique=True)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    withdrawn = models.BooleanField(default=False)

    def __str__(self):
        return self.reference


class PriceSummary(models.Model):
    """Computed from the parts, by a pipeline without a provider."""

    parts = models.IntegerField()
    highest = models.DecimalField(max_digits=8, decimal_places=2)

    def __str__(self):
        return f"{self.parts} parts"
