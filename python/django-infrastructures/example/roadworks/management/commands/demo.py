from django.core.management.base import BaseCommand
from django.db import transaction

from django_infrastructures.models import Infrastructure
from roadworks.data import load_infrastructures


class Command(BaseCommand):
    help = "Load the sample infrastructures once, then print them."

    def handle(self, **options):
        if not Infrastructure.objects.exists():
            with transaction.atomic():
                load_infrastructures()
        found = Infrastructure.objects.current().select_related("category__kind")
        for one in found.order_by("pk"):
            self.stdout.write(f"{one.valid} {one} ({one.category})")
