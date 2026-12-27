from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from council.data import load
from django_parliament.models import Chamber


class Command(BaseCommand):
    help = "Load an invented council, with a ballot and a debate."

    @transaction.atomic
    def handle(self, **options):
        if Chamber.objects.filter(code="demo-council").exists():
            raise CommandError("The demonstration is already loaded.")
        load()
