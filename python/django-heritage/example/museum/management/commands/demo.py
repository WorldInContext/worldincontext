from django.core.management.base import BaseCommand
from django.db import transaction

from django_heritage.models import Site
from museum.data import load_sites


class Command(BaseCommand):
    help = "Load the sample sites once, then print them."

    def handle(self, **options):
        if not Site.objects.exists():
            with transaction.atomic():
                load_sites()
        for site in Site.objects.current().select_related("kind").order_by("pk"):
            self.stdout.write(f"{site.valid} {site.kind}: {site} ({site.location})")
