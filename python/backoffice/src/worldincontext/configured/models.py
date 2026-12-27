from django.core.exceptions import ValidationError
from django.db import models, transaction
from django_data_bridge.audit import AuditedModel
from django_data_bridge.models import PipelineState
from django_data_coverage.models import Authority, Role
from django_geography_core.models import CodeScheme
from django_indicators.models import IndicatorDefinition, Unit
from django_providerkit_api.models import ApiSource


class FigureSource(AuditedModel):
    """What the records of a configured API are: figures about countries."""

    class Period(models.TextChoices):
        YEAR = "year", "The whole year"
        FIRST_DAY = "first_day", "1 January of the year"
        MONTH = "month", "The whole month (2026-01)"
        DAY = "day", "One day (2026-01-31)"

    api = models.OneToOneField(ApiSource, on_delete=models.CASCADE, related_name="figures")
    is_active = models.BooleanField(
        "active", default=False, help_text="Try the source first. Then it can be imported."
    )
    indicator = models.ForeignKey(IndicatorDefinition, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="+")
    domain = models.CharField(
        max_length=100, default="population", help_text="Type of data, as in the source rules."
    )
    period = models.CharField(
        max_length=10,
        choices=Period,
        default=Period.YEAR,
        help_text="What the figure of a period stands for.",
    )
    code_scheme = models.ForeignKey(
        CodeScheme,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The kind of code that the field “country” holds.",
    )
    authority = models.CharField(max_length=20, choices=Authority, default=Authority.INTERNATIONAL)
    support = models.CharField(
        "role",
        max_length=20,
        choices=[(role.value, role.label) for role in (Role.ENRICHMENT, Role.VALIDATION)],
        default=Role.VALIDATION,
        help_text="What the source is used for where another one is the reference.",
    )
    official_for = models.CharField(
        "only for",
        max_length=500,
        blank=True,
        help_text="Codes of the countries for which the source is used, such as FRA, DEU. "
        "Empty for all.",
    )
    refresh_days = models.PositiveSmallIntegerField(
        null=True, blank=True, default=7, help_text="Days between two imports."
    )

    class Meta:
        verbose_name = "use of the figures"
        verbose_name_plural = "use of the figures"

    def __str__(self):
        return str(self.api)

    def clean(self):
        super().clean()
        if hasattr(self, "api") and self.api.code in _coded():
            raise ValidationError(
                f"An import written in code is already called {self.api.code}: choose another "
                "code for this source."
            )

    @property
    def country_codes(self):
        return [code.strip() for code in self.official_for.split(",") if code.strip()]

    def export(self):
        names = ("domain", "period", "authority", "support", "refresh_days")
        return {
            "indicator": {"code": self.indicator.code, "name": self.indicator.name},
            "unit": {"code": self.unit.code, "name": self.unit.name},
            "code_scheme": self.code_scheme.key,
            "official_for": self.country_codes,
            **{name: getattr(self, name) for name in names},
        }

    @classmethod
    @transaction.atomic
    def load(cls, data, *, activate=False):
        """Create or replace a whole source, from what ``ConfiguredSourceAdmin`` exports.

        It has to be activated again, once it has been tried. Raises ``ValidationError``.
        """
        if not isinstance(data, dict) or not isinstance(data.get("figures"), dict):
            raise ValidationError("The description needs an object called “figures”.")
        data = dict(data)
        figures = data.pop("figures")
        api = ApiSource.load(data)
        try:
            values = {name: figures[name] for name in ("period", "authority", "support")}
            scheme = CodeScheme.objects.get(key=figures["code_scheme"])
            codes = [str(code) for code in figures.get("official_for", [])]
            for model, name in ((IndicatorDefinition, "indicator"), (Unit, "unit")):
                code, label = str(figures[name]["code"]), str(figures[name]["name"])
                values[name], _ = model.objects.get_or_create(code=code, defaults={"name": label})
        except (KeyError, TypeError) as error:
            raise ValidationError(f"“figures” is not complete: {error}.") from None
        except CodeScheme.DoesNotExist:
            raise ValidationError(
                f"Unknown code scheme '{figures['code_scheme']}': import the borders first."
            ) from None
        source = cls.objects.filter(api=api).first() or cls(api=api)
        source.is_active = activate
        source.domain = figures.get("domain", "population")
        source.refresh_days = figures.get("refresh_days")
        source.code_scheme, source.official_for = scheme, ", ".join(codes)
        for name, value in values.items():
            setattr(source, name, value)
        source.full_clean()
        source.save()
        return source

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            # The list of imports shows it at once.
            PipelineState.objects.update_or_create(
                code=self.api.code, defaults={"name": self.api.display_name}
            )


def _coded():
    from django_data_bridge import get_pipelines

    from .figures import ConfiguredFigures

    known = get_pipelines().items()
    return {code for code, one in known if not isinstance(one, ConfiguredFigures)}
