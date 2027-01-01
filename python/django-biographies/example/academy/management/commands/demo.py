from django.core.management.base import BaseCommand
from django.db import transaction

from academy.data import load_biographies
from django_biographies.models import Person


class Command(BaseCommand):
    help = "Load the sample people once, then print them."

    def handle(self, **options):
        if not Person.objects.exists():
            with transaction.atomic():
                load_biographies()
        for person in Person.objects.current().order_by("pk"):
            self.stdout.write(f"{person.valid} {person} ({person.description})")
