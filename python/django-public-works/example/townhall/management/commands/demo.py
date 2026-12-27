from django.core.management.base import BaseCommand
from django.db import transaction

from django_public_works.models import Work
from townhall.data import load_works


class Command(BaseCommand):
    help = "Load the sample works once, then print them."

    def handle(self, **options):
        if not Work.objects.exists():
            with transaction.atomic():
                load_works()
        for work in Work.objects.current().select_related("place").order_by("pk"):
            self.stdout.write(f"{work.valid} {work.place}: {work} {work.amounts}")
