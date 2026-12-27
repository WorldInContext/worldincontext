from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from django_temporal_core import PartialDate, TemporalRange
from pricing.models import Price, Product


class Command(BaseCommand):
    help = "Record, change and correct the price of a product, then look back in time."

    def handle(self, **options):
        product = Product.objects.create(name="Notebook")
        first = Price.objects.create(
            product=product,
            amount=Decimal("2.00"),
            valid=TemporalRange(PartialDate.year(2020), PartialDate.open()),
        )
        second = first.change(on=date(2024, 3, 1), amount=Decimal("2.50"))
        before_correction = timezone.now()
        second.correct(amount=Decimal("2.40"))

        prices = Price.objects.filter(product=product)
        self.show("Mid-2020, start known to the year", prices, date(2020, 6, 1))
        self.show("Mid-2022", prices, date(2022, 6, 1))
        self.show("April 2024, best knowledge", prices, date(2024, 4, 1))
        self.show("April 2024, before correction", prices, date(2024, 4, 1), before_correction)

    def show(self, label, prices, valid_at, known_at=None):
        price = prices.as_of(valid_at, known_at).with_certainty(valid_at).get()
        certainty = "certain" if price.certainly_valid else "possible"
        self.stdout.write(f"{label}: {price.amount} ({certainty})")
