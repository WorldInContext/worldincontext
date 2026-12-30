"""The description of a published dataset, for the packages that record what it says."""

from django.db import models

from .audit import AuditedModel


class SourceModel(AuditedModel):
    """A published dataset, precise enough for a reader to find its facts again."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=300)
    publisher = models.CharField(max_length=200)
    url = models.URLField(max_length=500, blank=True)
    license = models.CharField(max_length=200, blank=True)

    class Meta:
        abstract = True
        ordering = ["code"]

    def __str__(self):
        return self.name
