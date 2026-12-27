from django.db import models


class ExactDecimalField(models.DecimalField):
    """A PostgreSQL ``numeric`` without fixed scale, which keeps the digits as published.

    Django 6.1 allows this with a plain ``DecimalField``; Django 6.0 does not.
    """

    def check(self, **kwargs):
        missing_digits = {"fields.E130", "fields.E132"}
        return [error for error in super().check(**kwargs) if error.id not in missing_digits]

    def db_type(self, connection):
        return "numeric"

    def cast_db_type(self, connection):
        return "numeric"
