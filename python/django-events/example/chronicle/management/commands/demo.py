from django.core.management.base import BaseCommand
from django.db import transaction

from chronicle.data import load_events
from django_events.models import Event


class Command(BaseCommand):
    help = "Load the sample events once, then print them."

    def handle(self, **options):
        if not Event.objects.exists():
            with transaction.atomic():
                load_events()
        for event in Event.objects.current().select_related("category").order_by("pk"):
            self.stdout.write(f"{event.valid} {event.category}: {event} ({event.location})")
