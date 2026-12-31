"""Made-up infrastructures, on the hand-drawn map of django-geography-core."""

from datetime import date

from django.contrib.gis.geos import GEOSGeometry
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_infrastructures.models import Category, Infrastructure, Kind


def load_infrastructures():
    source = Source.objects.create(
        code="sample-infrastructures",
        name="Atlas d'exemple",
        publisher="Archives d'exemple",
        license="CC0 1.0",
        note="Infrastructures inventées.",
    )
    stations = Kind.objects.create(
        code="power-plants",
        name="Centrales électriques",
        description="Là où l'électricité est produite.",
        is_line=False,
        unit="MW",
    )
    roads = Kind.objects.create(code="roads", name="Routes", is_line=True, position=1)
    nuclear, hydro = (
        Category.objects.create(kind=stations, code=code, name=name, position=position)
        for position, (code, name) in enumerate(
            [("nuclear", "Nucléaire"), ("hydro", "Hydraulique")]
        )
    )
    major, minor = (
        Category.objects.create(kind=roads, code=code, name=name, position=position)
        for position, (code, name) in enumerate(
            [("major", "Grand axe"), ("secondary", "Route secondaire")]
        )
    )

    def add(category, shape, valid, **more):
        Infrastructure.objects.create(
            source=source, category=category, shape=GEOSGeometry(shape, srid=4326), valid=valid,
            **more,
        )  # fmt: skip

    still = PartialDate.open()
    lost = PartialDate.unknown()
    add(
        hydro, "POINT(1 45)", TemporalRange(PartialDate.year(1935), still),
        name="Barrage du Lac", size=120, place="Lac", published_on=date(2021, 6, 1),
    )  # fmt: skip
    # Nobody knows if it is still open after the last edition of the source.
    add(
        nuclear, "POINT(2 47)", TemporalRange(date(1978, 3, 1), lost),
        name="Centrale du Fleuve", size=900, owner="Énergie Exemple", published_on=date(1990, 1, 1),
    )  # fmt: skip
    add(hydro, "POINT(12 52)", TemporalRange(date(1950, 1, 1), still), name="Barrage de l'Est")
    # Only known to be there on a day.
    seen = {"valid": TemporalRange(lost, lost), "seen_on": date(1975, 1, 1)}
    seen["published_on"] = date(1975, 1, 1)
    add(major, "LINESTRING(0 45, 2 47, 12 52)", name="A1", **seen)
    add(minor, "LINESTRING(1 45, 1 46)", rank=2, **seen)
