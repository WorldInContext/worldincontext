from django.db import models


class Supplier(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True, db_comment="Private: no query reads it.")

    def __str__(self):
        return self.name


class Part(models.Model):
    code = models.CharField(max_length=20, unique=True)
    quantity = models.IntegerField(null=True, blank=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)

    def __str__(self):
        return self.code
