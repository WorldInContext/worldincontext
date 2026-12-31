"""An indicator described in the code, with the imports that fill it, for any line."""

from dataclasses import dataclass

from django_indicators.models import (
    Dimension,
    DimensionValue,
    IndicatorDefinition,
    IndicatorDisplay,
    Scale,
    Unit,
)

from worldincontext.figures.pipelines import DivisionFigures, FigurePipeline

#: For what is worse when it is higher.
RED = "#B3261E"


@dataclass(frozen=True)
class Statistic:
    """An indicator, and how the readers first see it. An administrator can change that."""

    code: str
    name: str
    definition: str
    #: Code, name and symbol, which can be empty.
    unit: tuple[str, str, str]
    #: Where each colour starts.
    limits: str
    position: int
    #: One of ``worldincontext.themes``.
    theme: str
    decimals: int = 0
    #: Of the map. Empty for the usual ones; ``low_color`` is for what can be under 0.
    color: str = ""
    low_color: str = ""
    #: Not for what comes in waves or changes from one month to the next: see ``IndicatorDisplay``.
    keeps_last: bool = True
    #: Code, name and values of what the figures are split by, if they are.
    dimension: tuple[str, str, dict[str, str]] | None = None

    @classmethod
    def from_description(cls, description, **others):
        """The indicator of a source without code, that this one completes. See ``configured``.

        ``others`` are the fields that the description does not give.
        """
        figures = description["figures"]
        indicator, unit, display = (figures[name] for name in ("indicator", "unit", "display"))
        return cls(
            code=indicator["code"],
            name=indicator["name"],
            definition=indicator["definition"],
            unit=(unit["code"], unit["name"], unit.get("symbol", "")),
            limits=display["limits"],
            position=display["position"],
            theme=display["theme"],
            decimals=display["decimals"],
            **others,
        )

    def show(self):
        """Create what is missing, and leave the rest as an administrator chose it."""
        code, name, symbol = self.unit
        unit, _ = Unit.objects.get_or_create(code=code, defaults={"name": name, "symbol": symbol})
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
                "low_color": self.low_color,
                "keeps_last": self.keeps_last,
            },
        )
        if self.dimension:
            code, name, values = self.dimension
            dimension, _ = Dimension.objects.get_or_create(code=code, defaults={"name": name})
            indicator.dimensions.add(dimension)
            for code, name in values.items():
                DimensionValue.objects.get_or_create(
                    dimension=dimension, code=code, defaults={"name": name}
                )


class StatisticPipeline(FigurePipeline):
    """Gives an import the indicator and the unit of its statistic."""

    statistic: Statistic

    @property
    def indicator(self):
        return self.statistic.code

    @property
    def unit(self):
        return self.statistic.unit[0]

    def prepare(self):
        self.statistic.show()
        super().prepare()


class CountryStatistic(StatisticPipeline):
    """A statistic of whole countries, that some of them do not have."""

    followed_by = ()
    is_expected_everywhere = False


class DivisionStatistic(CountryStatistic, DivisionFigures):
    """A statistic of the parts of a country, such as its regions and departments."""
