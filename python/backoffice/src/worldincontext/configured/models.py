from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _
from django_data_bridge.models import PipelineState
from django_data_coverage.models import Authority, Role
from django_geography_core.models import CodeScheme
from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Scale, Unit
from django_providerkit.sources import ApiSource
from django_temporal_core.audit import AuditedModel

#: What a description can say of the display, besides its unit.
_DISPLAY = (
    "is_published", "position", "label", "theme", "decimals", "scale", "classes", "limits",
    "color", "low_color", "keeps_last",
)  # fmt: skip


class FigureSource(AuditedModel):
    """What the records of a configured API are: figures about countries."""

    class Period(models.TextChoices):
        YEAR = "year", _("The whole year")
        FIRST_DAY = "first_day", _("1 January of the year")
        MONTH = "month", _("The whole month (2026-01)")
        DAY = "day", _("One day (2026-01-31)")

    api = models.OneToOneField(
        ApiSource, verbose_name=_("api"), on_delete=models.CASCADE, related_name="figures"
    )
    is_active = models.BooleanField(
        _("active"), default=False, help_text=_("Try the source first. Then it can be imported.")
    )
    indicator = models.ForeignKey(
        IndicatorDefinition, verbose_name=_("indicator"), on_delete=models.PROTECT, related_name="+"
    )
    unit = models.ForeignKey(
        Unit, verbose_name=_("unit"), on_delete=models.PROTECT, related_name="+"
    )
    period = models.CharField(
        _("period"),
        max_length=10,
        choices=Period,
        default=Period.YEAR,
        help_text=_("What the figure of a period stands for."),
    )
    code_scheme = models.ForeignKey(
        CodeScheme,
        verbose_name=_("code scheme"),
        on_delete=models.PROTECT,
        related_name="+",
        help_text=_("The kind of code that the field “country” holds."),
    )
    authority = models.CharField(
        _("authority"), max_length=20, choices=Authority, default=Authority.INTERNATIONAL
    )
    support = models.CharField(
        _("role"),
        max_length=20,
        choices=[(role.value, role.label) for role in (Role.ENRICHMENT, Role.VALIDATION)],
        default=Role.VALIDATION,
        help_text=_("What the source is used for where another one is the reference."),
    )
    official_for = models.CharField(
        _("only for"),
        max_length=500,
        blank=True,
        help_text=_(
            "Codes of the countries for which the source is used, such as FRA, DEU. Empty for all."
        ),
    )
    is_expected_everywhere = models.BooleanField(
        _("expected everywhere"),
        default=True,
        help_text=_(
            "Untick it if many countries never have this figure: they are not listed among "
            "the missing data."
        ),
    )
    refresh_days = models.PositiveSmallIntegerField(
        _("refresh days"),
        null=True,
        blank=True,
        default=7,
        help_text=_("Days between two imports."),
    )

    class Meta:
        verbose_name = _("use of the figures")
        verbose_name_plural = _("use of the figures")

    def __str__(self):
        return str(self.api)

    def clean(self):
        super().clean()
        if hasattr(self, "api") and self.api.code in _coded():
            raise ValidationError(
                _(
                    "An import written in code is already called %(code)s: choose another code for "
                    "this source."
                )
                % {"code": self.api.code}
            )

    @property
    def country_codes(self):
        return [code.strip() for code in self.official_for.split(",") if code.strip()]

    def export(self):
        names = ("period", "authority", "support", "is_expected_everywhere", "refresh_days")
        display = IndicatorDisplay.objects.filter(indicator=self.indicator).first()
        return {
            "indicator": _describe(self.indicator, "definition"),
            "unit": _describe(self.unit, "symbol"),
            "code_scheme": self.code_scheme.key,
            "official_for": self.country_codes,
            **{name: getattr(self, name) for name in names},
            **({"display": {name: getattr(display, name) for name in _DISPLAY}} if display else {}),
        }

    @classmethod
    @transaction.atomic
    def load(cls, data, *, activate=False):
        """Create or replace a whole source, from what ``ConfiguredSourceAdmin`` exports.

        It has to be activated again, once it has been tried. The indicator, its unit and its
        display are only created: what an administrator chose for them stays. Raises
        ``ValidationError``.
        """
        if not isinstance(data, dict) or not isinstance(data.get("figures"), dict):
            raise ValidationError(_("The description needs an object called “figures”."))
        data = dict(data)
        figures = data.pop("figures")
        api = ApiSource.load(data)
        try:
            values = {name: figures[name] for name in ("period", "authority", "support")}
            scheme = CodeScheme.objects.get(key=figures["code_scheme"])
            codes = [str(code) for code in figures.get("official_for", [])]
            for model, name, more in (
                (IndicatorDefinition, "indicator", "definition"),
                (Unit, "unit", "symbol"),
            ):
                code, label = str(figures[name]["code"]), str(figures[name]["name"])
                defaults = {"name": label, more: str(figures[name].get(more, ""))}
                values[name], __ = model.objects.get_or_create(code=code, defaults=defaults)
        except (KeyError, TypeError) as error:
            raise ValidationError(
                _("“figures” is not complete: %(error)s.") % {"error": error}
            ) from None
        except CodeScheme.DoesNotExist:
            raise ValidationError(
                _("Unknown code scheme '%(scheme)s': import the borders first.")
                % {"scheme": figures["code_scheme"]}
            ) from None
        source = cls.objects.filter(api=api).first() or cls(api=api)
        source.is_active = activate
        source.refresh_days = figures.get("refresh_days")
        source.is_expected_everywhere = figures.get("is_expected_everywhere", True)
        source.code_scheme, source.official_for = scheme, ", ".join(codes)
        for name, value in values.items():
            setattr(source, name, value)
        source.full_clean()
        source.save()
        if "display" in figures:
            _show(source.indicator, source.unit, figures["display"])
        return source

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            # The list of imports shows it at once.
            PipelineState.objects.update_or_create(
                code=self.api.code, defaults={"name": self.api.display_name}
            )


def _describe(named, more):
    """Its code and its name, and ``more`` unless it is empty."""
    extra = {more: getattr(named, more)} if getattr(named, more) else {}
    return {"code": named.code, "name": named.name, **extra}


def _show(indicator, unit, choices):
    """Create the display of an indicator that has none."""
    if not isinstance(choices, dict) or (unknown := sorted(set(choices) - set(_DISPLAY))):
        reason = (
            f"unknown entries: {', '.join(unknown)}" if isinstance(choices, dict) else "no object"
        )
        raise ValidationError(_("“display” cannot be used: %(reason)s.") % {"reason": reason})
    if IndicatorDisplay.objects.filter(indicator=indicator).exists():
        return
    # Limits that are given are not computed.
    scale = Scale.MANUAL if choices.get("limits") else Scale.QUANTILES
    display = IndicatorDisplay(indicator=indicator, unit=unit, **{"scale": scale, **choices})
    display.full_clean()
    display.save()


def _coded():
    from django_data_bridge import get_pipelines

    from .figures import ConfiguredFigures

    known = get_pipelines().items()
    return {code for code, one in known if not isinstance(one, ConfiguredFigures)}
