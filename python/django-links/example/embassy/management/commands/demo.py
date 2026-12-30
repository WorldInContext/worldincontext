from django.core.management.base import BaseCommand
from django.db import transaction

from django_links.models import Link
from embassy.data import load_links


class Command(BaseCommand):
    help = "Load the sample links once, then print them."

    def handle(self, **options):
        if not Link.objects.exists():
            with transaction.atomic():
                load_links()
        links = Link.objects.current().select_related("origin", "destination", "kind")
        for link in links.order_by("pk"):
            self.stdout.write(f"{link.valid} {link} {link.value or ''}".rstrip())
