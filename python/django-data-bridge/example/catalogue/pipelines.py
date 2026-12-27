import csv
from decimal import Decimal

from data_bridge import DataProvider, Fact, Rejection

from django_data_bridge import Pipeline


class PartsProvider(DataProvider):
    name = "parts"
    display_name = "Supplier catalogue"
    publisher = "Fictional supplier"
    license = "CC0"
    dataset_version = "1"

    def read(self, path):
        with path.open(newline="", encoding="utf-8") as file:
            yield from csv.DictReader(file)


class PartSink:
    """Stores parts one by one. A negative price stands for a rule of the destination."""

    def apply(self, changes, targets):
        from .models import Part

        written, failures = {}, {}
        for key, price in (changes.created | changes.updated).items():
            if Decimal(price) < 0:
                failures[key] = "Negative price."
                continue
            part, _ = Part.objects.update_or_create(
                reference=key, defaults={"price": Decimal(price), "withdrawn": False}
            )
            written[key] = str(part.pk)
        Part.objects.filter(pk__in=[targets[key] for key in changes.withdrawn]).update(
            withdrawn=True
        )
        return written, failures


class Parts(Pipeline):
    code = "parts"
    name = "Parts of the supplier"
    provider = PartsProvider()
    followed_by = ("price-list",)

    def facts(self, records, dataset):
        for row in records:
            if row["price"]:
                yield Fact(row["reference"], row["price"])
            else:
                yield Rejection(row["reference"], "No price.")

    def get_sink(self):
        return PartSink()


class PriceSummarySink:
    def apply(self, changes, targets):
        from .models import PriceSummary

        for payload in (changes.created | changes.updated).values():
            PriceSummary.objects.update_or_create(pk=1, defaults=payload)
        return {}, {}


class PriceList(Pipeline):
    code = "price-list"
    name = "Summary of the prices"

    def facts(self, records, dataset):
        from .models import Part

        prices = list(Part.objects.filter(withdrawn=False).values_list("price", flat=True))
        if prices:
            yield Fact("summary", {"parts": len(prices), "highest": str(max(prices))})

    def get_sink(self):
        return PriceSummarySink()
