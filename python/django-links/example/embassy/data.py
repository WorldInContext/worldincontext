"""Made-up links between invented countries."""

from datetime import date

from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_links.models import Kind, Link, Party

COUNTRY, ORGANIZATION = "country", "organization"


def load_links(parties=None):
    """Create the sample links, between ``parties`` if they are given: kind, key and label."""
    source = Source.objects.create(
        code="sample-links",
        name="Annuaire d'exemple",
        publisher="Archives d'exemple",
        license="CC0 1.0",
        note="Liens inventés.",
    )
    member = Kind.objects.create(
        code="membership",
        name="Membre de",
        reverse_name="Membres",
        theme="Alliances",
    )
    sales = Kind.objects.create(
        code="exports",
        name="Vend à",
        reverse_name="Achète à",
        theme="Commerce",
        unit="USD",
        position=1,
    )
    north, south, island = (
        Party.objects.create(kind=kind, key=key, label=label)
        for kind, key, label in parties
        or ((COUNTRY, "north", "Nord"), (COUNTRY, "south", "Sud"), (COUNTRY, "island", "Île"))
    )
    union = Party.objects.create(kind=ORGANIZATION, key="union", label="Union d'exemple")

    def link(kind, origin, destination, valid, value=None, **more):
        Link.objects.create(
            source=source, kind=kind, origin=origin, destination=destination, valid=valid,
            value=value, **more,
        )  # fmt: skip

    link(member, north, union, TemporalRange(date(1960, 1, 1), PartialDate.open()))
    # Only the year of the entry is known.
    link(member, south, union, TemporalRange(PartialDate.year(1980), date(1990, 1, 1)))
    for year, value in ((1978, 400), (1979, 500)):
        link(sales, north, south, TemporalRange.whole_year(year), value)
    link(sales, north, island, TemporalRange.whole_year(1979), 2000)
    link(sales, south, north, TemporalRange.whole_year(1979), 300)
