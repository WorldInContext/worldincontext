from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from django_data_coverage.models import Dataset
from django_data_coverage.resolver import resolve
from samples.data import load_map, load_sensors


class Command(BaseCommand):
    help = "Load the sample data once, then print what can be opened."

    def handle(self, **options):
        if not Dataset.objects.exists():
            with transaction.atomic():
                load_map()
                load_sensors()
        for domain, kind, day, keys in (
            ("population", "territory", date(1980, 1, 1), ["FRA", "DEU", "BRA"]),
            ("population", "territory", date(2000, 1, 1), ["FRA", "DEU", "BRA"]),
            ("population", "territory", date(2020, 1, 1), ["FRA", "DEU", "BRA"]),
            ("climate", "sensor", date(2026, 3, 2), ["attic", "cellar"]),
        ):
            self.stdout.write(f"{domain}, {day}")
            for key, found in resolve(domain, kind, day, subject_keys=keys).items():
                allowed = ", ".join(sorted(found.capabilities)) or "nothing to open"
                self.stdout.write(f"  {key}: {found.status} ({allowed})")
