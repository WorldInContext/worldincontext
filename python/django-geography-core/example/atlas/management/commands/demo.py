from datetime import date

from django.contrib.gis.geos import GEOSGeometry
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_temporal_core import PartialDate, TemporalRange

from django_geography_core.models import (
    GeometryVersion,
    Perspective,
    RelationType,
    Territory,
    TerritoryName,
    TerritoryRelation,
)

SOURCE = "Hand-drawn demonstration outline, not a real border"
REUNIFICATION = date(1990, 10, 3)
WEST_DAYS = TemporalRange(date(1949, 5, 23), REUNIFICATION)
EAST_DAYS = TemporalRange(date(1949, 10, 7), REUNIFICATION)

FRANCE = "-4.8 48.4, 2.5 51.1, 8.2 49, 7.5 43.8, 3.1 42.4, -1.8 43.4, -1.2 46, -4.8 48.4"
WEST = "6 51.8, 8.6 54.9, 10.9 54, 10.5 51.5, 12.3 50.2, 13.8 48.8, 13 47.5, 7.6 47.6, 6 51.8"
EAST = "10.9 54, 14.2 53.9, 15 51, 12.3 50.2, 10.5 51.5, 10.9 54"
GERMANY = (
    "6 51.8, 8.6 54.9, 10.9 54, 14.2 53.9, 15 51, 12.3 50.2, 13.8 48.8, 13 47.5, 7.6 47.6, 6 51.8"
)


class Command(BaseCommand):
    help = "Record schematic outlines around a border change, then compare 1980 and 2020."

    @transaction.atomic
    def handle(self, **options):
        if Perspective.objects.filter(key="demo").exists():
            raise CommandError("The demonstration data is already there.")
        self.perspective = Perspective.objects.create(key="demo", name="Demonstration")

        now = PartialDate.open()
        self.add("France", FRANCE, TemporalRange(date(1962, 7, 5), now))
        west = self.add("Allemagne de l'Ouest", WEST, WEST_DAYS)
        east = self.add("Allemagne de l'Est", EAST, EAST_DAYS)
        germany = self.add("Allemagne", GERMANY, TemporalRange(REUNIFICATION, now))

        successor = RelationType.objects.create(key="successor-of", name="successor of")
        for predecessor in (west, east):
            TerritoryRelation.objects.create(
                subject=germany,
                type=successor,
                object=predecessor,
                perspective=self.perspective,
                valid=TemporalRange(REUNIFICATION, now),
                source=SOURCE,
            )

        self.show(date(1980, 6, 1))
        self.show(date(2020, 6, 1))

    def add(self, name, outline, valid):
        territory = Territory.objects.create(label=name)
        fact = {"territory": territory, "valid": valid, "source": SOURCE}
        TerritoryName.objects.create(name=name, language="fr", **fact)
        shape = GEOSGeometry(f"POLYGON(({outline}))", srid=4326)
        GeometryVersion.objects.create(geometry=shape, perspective=self.perspective, **fact)
        return territory

    def show(self, day):
        shapes = GeometryVersion.objects.as_of(day).filter(perspective=self.perspective)
        names = shapes.order_by("id").values_list("territory__label", flat=True)
        self.stdout.write(f"{day}: {', '.join(names)}")
