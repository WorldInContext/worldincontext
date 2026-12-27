from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from django_indicators.models import Observation, Series
from samples.data import load_factory, load_population


class Command(BaseCommand):
    help = "Load the sample data once, then print it."

    def handle(self, **options):
        if not Series.objects.exists():
            with transaction.atomic():
                load_population()
                load_factory()
        for day in (date(1980, 1, 1), date(2020, 1, 1), date(2026, 3, 2)):
            self.stdout.write(f"{day}")
            observations = Observation.objects.as_of(day).select_related(
                "series__indicator", "series__subject", "series__source"
            )
            for observation in observations.order_by("series"):
                self.stdout.write(f"  {observation.series}: {observation}")
