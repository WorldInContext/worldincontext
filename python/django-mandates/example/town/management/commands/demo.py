from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from django_mandates.models import Role, Term
from town.data import load_town


class Command(BaseCommand):
    help = "Load the sample data once, then print who was in office."

    def handle(self, **options):
        if not Role.objects.exists():
            with transaction.atomic():
                load_town()
        for day in (date(2010, 1, 1), date(2018, 1, 1), date(2026, 1, 1)):
            self.stdout.write(f"{day}")
            terms = Term.objects.as_of(day).select_related("person", "office__role", "source")
            for term in terms.order_by("office__role", "pk"):
                self.stdout.write(f"  {term} ({term.source})")
