"""Merge the periods of the coverage that follow each other, as every import does now."""

from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction
from django_data_coverage.models import CoverageRecord, Dataset

from worldincontext.publication import merged

#: What must be the same for two periods to be one.
_SAME = (
    "domain", "subject_kind", "subject_key", "granularity", "stage", "is_complete", "expires_at",
    "audience",
)  # fmt: skip


class Command(BaseCommand):
    help = "Merge the periods of the coverage that follow each other. It can run again."

    def handle(self, **options):
        before = after = 0
        for dataset in Dataset.objects.order_by("code"):
            had, has = _merge(dataset)
            before, after = before + had, after + has
            if has < had:
                self.stdout.write(f"{dataset.code}: {had} periods, now {has}")
        self.stdout.write(f"{before} periods, now {after}.")


@transaction.atomic
def _merge(dataset):
    # An import replaces the coverage too: it waits for its turn.
    Dataset.objects.select_for_update().get(pk=dataset.pk)
    known, count = defaultdict(list), 0
    rows = CoverageRecord.objects.filter(dataset=dataset).order_by()
    for *same, start, end in rows.values_list(*_SAME, "valid_from", "valid_to").iterator():
        known[tuple(same)].append((start, end))
        count += 1
    records = [
        CoverageRecord(**dict(zip(_SAME, same, strict=True)), valid_from=start, valid_to=end)
        for same, days in known.items()
        for start, end in merged(days)
    ]
    if len(records) < count:
        dataset.replace_coverage(records)
    return count, len(records)
