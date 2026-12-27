from decimal import Context, Decimal

from django.core.exceptions import ValidationError
from django.db import models

#: Significant digits that SQLite, which stores decimals as floats, returns unchanged.
SQLITE_DIGITS = 15
_WIDE = Context(prec=60)


class ExactDecimalField(models.DecimalField):
    """A ``DecimalField`` that refuses a number it would alter instead of rounding it.

    Databases store a fixed number of decimals. ``DecimalsField`` keeps how many were
    published, and ``restore`` puts the number back as it was written.
    """

    def published(self, value) -> Decimal:
        if isinstance(value, float):
            raise TypeError("Use a Decimal or a string: a float would add digits to the figure.")
        return self.clean(value, None)

    def get_db_prep_save(self, value, connection):
        if value is not None and not hasattr(value, "resolve_expression"):
            value = self.published(value)
            digits = "".join(map(str, value.as_tuple().digits)).strip("0")
            if connection.vendor == "sqlite" and len(digits) > SQLITE_DIGITS:
                raise ValidationError(
                    f"SQLite cannot store more than {SQLITE_DIGITS} significant digits exactly."
                )
        return super().get_db_prep_save(value, connection)

    @staticmethod
    def restore(value: Decimal, decimals: int) -> Decimal:
        return value.quantize(Decimal(1).scaleb(-decimals), context=_WIDE)


class DecimalsField(models.PositiveSmallIntegerField):
    """The number of decimals written in the ``ExactDecimalField`` named ``of``."""

    def __init__(self, *args, of, **kwargs):
        self.of = of
        super().__init__(*args, **{"null": True, "editable": False} | kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        return name, path, args, {**kwargs, "of": self.of}

    def pre_save(self, instance, add):
        value = getattr(instance, self.of)
        decimals = None
        if value is not None:
            published = instance._meta.get_field(self.of).published(value)
            decimals = max(0, -published.as_tuple().exponent)
        setattr(instance, self.attname, decimals)
        return decimals
