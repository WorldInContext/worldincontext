from django.core.management.base import BaseCommand
from django.db import transaction

from ballot.data import load_elections
from django_elections.models import Result


class Command(BaseCommand):
    help = "Load the sample elections once, then print their results."

    def handle(self, **options):
        if not Result.objects.exists():
            with transaction.atomic():
                load_elections()
        for result in Result.objects.current().select_related("election").order_by("pk"):
            self.stdout.write(f"{result}: {result.voters} voters, {result.votes}")
