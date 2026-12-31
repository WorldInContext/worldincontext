"""An indicator described in the code, with the imports that fill it, for any line."""

from dataclasses import dataclass

from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Scale, Unit

from worldincontext.figures.pipelines import DivisionFigures, FigurePipeline


@dataclass(frozen=True)
class Statistic:
    """An indicator, and how the readers first see it. An administrator can change that."""

    code: str
    name: str
    definition: str
    unit: tuple[str, str]
    limits: str
    position: int
    #: One of ``worldincontext.themes``.
    theme: str
    symbol: str = ""
    decimals: int = 0
    #: Red, for what is worse when it is higher.
    color: str = "#B3261E"

    @classmethod
    def from_description(cls, description):
        """The indicator of a source without code, that this one completes. See ``configured``."""
        figures = description["figures"]
        indicator, unit, display = (figures[name] for name in ("indicator", "unit", "display"))
        return cls(
            code=indicator["code"],
            name=indicator["name"],
            definition=indicator["definition"],
            unit=(unit["code"], unit["name"]),
            symbol=unit.get("symbol", ""),
            limits=display["limits"],
            position=display["position"],
            theme=display["theme"],
            decimals=display["decimals"],
        )

    def show(self):
        """Create what is missing, and leave the rest as an administrator chose it."""
        unit, _ = Unit.objects.get_or_create(
            code=self.unit[0], defaults={"name": self.unit[1], "symbol": self.symbol}
        )
        indicator, _ = IndicatorDefinition.objects.get_or_create(
            code=self.code, defaults={"name": self.name, "definition": self.definition}
        )
        IndicatorDisplay.objects.get_or_create(
            indicator=indicator,
            defaults={
                "unit": unit,
                "is_published": True,
                "position": self.position,
                "theme": self.theme,
                "decimals": self.decimals,
                "scale": Scale.MANUAL,
                "limits": self.limits,
                "color": self.color,
            },
        )


class _Shown(FigurePipeline):
    """Gives an import the indicator and the unit of its statistic."""

    statistic: Statistic
    followed_by = ()
    is_expected_everywhere = False

    @property
    def indicator(self):
        return self.statistic.code

    @property
    def unit(self):
        return self.statistic.unit[0]

    def prepare(self):
        self.statistic.show()
        super().prepare()


class CountryStatistic(_Shown):
    """A statistic of whole countries."""


class DivisionStatistic(_Shown, DivisionFigures):
    """A statistic of the parts of a country, such as its regions and departments."""
