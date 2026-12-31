"""Made-up events of an invented country."""

from datetime import date
from decimal import Decimal

from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Place, Source

from django_events.models import Category, Event


def load_events():
    source = Source.objects.create(
        code="sample-events",
        name="Chronique d'exemple",
        publisher="Archives d'exemple",
        license="CC0 1.0",
        note="Événements inventés.",
    )
    epidemic = Category.objects.create(code="epidemic", name="Épidémie")
    treaty = Category.objects.create(code="treaty", name="Traité", position=1)
    war = Category.objects.create(code="war", name="Guerre", position=2)
    fight = Category.objects.create(code="fight", name="Bataille", position=3)
    for code, name, latitude, longitude, area in (
        # In the middle of the hand-drawn France of the other examples.
        ("1", "Ville-Exemple", "46.5", "2.5", "50"),
        ("2", "Pays-Exemple", "47", "2.4", "500000"),
        ("3", "Continent", "48", "9", "10000000"),
        # Two battlefields, whose size is not known.
        ("B1", "Bataille du Gué", "46.6", "2.4", None),
        ("B2", "Siège du Fort", "46.2", "2.9", None),
    ):
        Place.objects.create(
            scheme="sample",
            code=code,
            name=name,
            latitude=Decimal(latitude),
            longitude=Decimal(longitude),
            area_km2=area and Decimal(area),
            citation="Archives d'exemple",
        )
    Event.objects.create(
        source=source,
        category=epidemic,
        title="Peste",
        location="Exempleville and Exampleland",
        places=[{"scheme": "sample", "code": code} for code in ("1", "2")],
        deaths=12000,
        citation="Dupont, 1999",
        # The years are known, not the days.
        valid=TemporalRange(
            PartialDate.year(1979), PartialDate.between(date(1981, 1, 2), date(1982, 1, 1))
        ),
    )
    Event.objects.create(
        source=source,
        category=epidemic,
        title="Grippe",
        location="Continent and the world",
        places=[{"scheme": "sample", "code": "3"}],
        deaths_below=10000,
        valid=TemporalRange(
            PartialDate.year(1980), PartialDate.between(date(1980, 1, 2), date(1981, 1, 1))
        ),
    )
    Event.objects.create(
        source=source,
        category=treaty,
        title="Traité sans lieu",
        valid=TemporalRange(date(1980, 6, 1), date(1980, 6, 2)),
    )
    Event.objects.create(
        source=source,
        category=war,
        code="W1",
        title="Guerre d'Exemple",
        location="Exampleland",
        valid=TemporalRange(date(1960, 1, 1), date(1961, 6, 1)),
    )
    for code, title, first, end in (
        ("B1", "Bataille du Gué", date(1960, 3, 10), date(1960, 3, 13)),
        ("B2", "Siège du Fort", date(1960, 5, 1), date(1960, 7, 1)),
    ):
        Event.objects.create(
            source=source,
            category=fight,
            code=code,
            part_of=["W1"],
            title=title,
            places=[{"scheme": "sample", "code": code}],
            valid=TemporalRange(first, end),
        )
