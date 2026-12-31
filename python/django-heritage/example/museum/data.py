"""Made-up sites of an invented country."""

from datetime import date
from decimal import Decimal

from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_heritage.models import Kind, Site, Start


def load_sites():
    source = Source.objects.create(
        code="sample-heritage",
        name="Inventaire d'exemple",
        publisher="Musée d'exemple",
        license="CC0 1.0",
        note="Sites inventés.",
    )
    world = Kind.objects.create(
        code="world-heritage", name="Patrimoine mondial", description="Une liste d'exemple."
    )
    monument = Kind.objects.create(code="monument", name="Monuments", position=1)
    # In the hand-drawn France of the other examples.
    Site.objects.create(
        source=source, kind=world, code="W1", name="Vieille ville d'Exemple", nature="Culturel",
        location="Pays-Exemple", latitude=Decimal("46.5"), longitude=Decimal("2.5"),
        starts_when=Start.LISTED, renown=20, url="https://example.org/W1",
        protections=[{"name": "Patrimoine mondial", "since": "1979"}],
        valid=TemporalRange(PartialDate.year(1979), PartialDate.open()),
    )  # fmt: skip
    Site.objects.create(
        source=source, kind=world, code="W2", name="Vallée retirée", nature="Naturel",
        starts_when=Start.LISTED, renown=5,
        valid=TemporalRange(date(1985, 1, 1), date(2009, 6, 25)),
    )  # fmt: skip
    Site.objects.create(
        source=source, kind=monument, code="M1", name="Château d'Exemple", nature="château",
        location="Ville-Exemple, Pays-Exemple",
        latitude=Decimal("46.6"), longitude=Decimal("2.4"),
        starts_when=Start.BUILT, built="XIIe siècle", renown=30,
        protections=[{"name": "Monument historique", "since": "1862"}],
        valid=TemporalRange(PartialDate.century(12), PartialDate.open()),
    )  # fmt: skip
