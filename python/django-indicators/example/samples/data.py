"""Sample data: real population figures, and an invented factory indicator."""

from datetime import date, timedelta

from django_temporal_core import TemporalRange
from django_temporal_core.models import Source

from django_indicators.models import (
    Dimension,
    IndicatorDefinition,
    MethodVersion,
    Observation,
    ObservationStatus,
    Series,
    Subject,
    Unit,
)


def on_day(day):
    return TemporalRange(day, day + timedelta(days=1))


def load_population(key="FRA"):
    """Population of France in 1980 and 2020, from two sources that cover different areas.

    ``key`` identifies France in the application that owns the territories.

    Figures read on 2026-12-27: Insee page 7746154, and the FRED copy of the World Bank series.
    """
    population = IndicatorDefinition.objects.get_or_create(
        code="population", defaults={"name": "Population"}
    )[0]
    persons = Unit.objects.get_or_create(code="person", defaults={"name": "Persons"})[0]
    france = Subject.objects.create(kind="territory", key=key, label="France")
    insee = Series.objects.create(
        indicator=population,
        subject=france,
        unit=persons,
        population="Population au 1er janvier, France métropolitaine",
        source=Source.objects.create(
            code="insee-bilan-demographique-2023",
            name="Bilan démographique 2023 - Tableaux rétrospectifs",
            publisher="Insee",
            url="https://www.insee.fr/fr/statistiques/7746154",
        ),
    )
    for year, value in ((1980, 53731387), (2020, 65269154)):
        Observation.objects.create(
            series=insee,
            valid=on_day(date(year, 1, 1)),
            value=value,
            published_on=date(2024, 1, 16),
        )
    world_bank = Series.objects.create(
        indicator=population,
        subject=france,
        unit=persons,
        source=Source.objects.create(
            code="world-bank-sp.pop.totl",
            name="World Development Indicators, SP.POP.TOTL",
            publisher="World Bank",
            url="https://fred.stlouisfed.org/data/POPTOTFRA647NWDB",
        ),
    )
    for year, value in ((1980, 55274184), (2020, 67601110)):
        Observation.objects.create(
            series=world_bank, valid=TemporalRange.whole_year(year), value=value
        )
    return insee, world_bank


def load_factory():
    """Defects of a press, by shift: a zero, a figure nobody collected and one that cannot exist."""
    shift = Dimension.objects.create(code="shift", name="Shift")
    defects = IndicatorDefinition.objects.create(code="defects", name="Defective parts")
    defects.dimensions.add(shift)
    common = {
        "indicator": defects,
        "subject": Subject.objects.create(kind="machine", key="press-3", label="Press 3"),
        "source": Source.objects.create(code="mes", name="Workshop log", publisher="Factory"),
        "unit": Unit.objects.create(code="part", name="Parts"),
    }
    method = MethodVersion.objects.create(code="visual-inspection", version="2")
    figures = {
        "day": {"value": 0},
        "evening": {"status": ObservationStatus.NOT_COLLECTED},
        "night": {"status": ObservationStatus.NOT_APPLICABLE},
    }
    for code, figure in figures.items():
        shift.values.create(code=code, name=code.capitalize())
        Observation.objects.create(
            series=Series.objects.create(**common, dimensions={"shift": code}),
            valid=on_day(date(2026, 3, 2)),
            method=method,
            **figure,
        )
