"""Made-up events of an invented country."""

from datetime import date
from decimal import Decimal

from django_temporal_core import PartialDate, TemporalRange

from django_events.models import Category, Event, Place, Source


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
    for code, name, latitude, longitude, area in (
        # In the middle of the hand-drawn France of the other examples.
        ("1", "Ville-Exemple", "46.5", "2.5", "50"),
        ("2", "Pays-Exemple", "47", "2.4", "500000"),
        ("3", "Continent", "48", "9", "10000000"),
    ):
        Place.objects.create(
            scheme="sample",
            code=code,
            name=name,
            latitude=Decimal(latitude),
            longitude=Decimal(longitude),
            area_km2=Decimal(area),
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
