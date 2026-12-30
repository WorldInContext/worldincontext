"""Say for which places and days a source knows who governs."""

from collections import defaultdict
from datetime import date

from django.db import transaction
from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset, SourceRule, Stage
from django_mandates.models import Term

DOMAIN = "government"
KIND = "territory"


@transaction.atomic
def publish(source, *, authority, support):
    """Recompute the coverage of ``source``, which has the code of its dataset.

    Unlike figures, a term also counts on the days when it is only possible: the answer then
    says that it is not certain.
    """
    dataset, _ = Dataset.objects.update_or_create(
        code=source.code,
        defaults={
            "name": source.name[:200],
            "source": source.publisher,
            "url": source.url,
            "license": source.license,
        },
    )
    terms = Term.objects.current().filter(source=source, office__subject_kind=KIND)
    periods = defaultdict(list)
    for key, start, end in terms.values_list(
        "office__subject_key", "valid_from_earliest", "valid_to_latest"
    ).iterator():
        periods[key].append((start or date.min, end or date.max))
    dataset.replace_coverage(
        CoverageRecord(
            domain=DOMAIN,
            subject_kind=KIND,
            subject_key=key,
            valid_from=None if start == date.min else start,
            valid_to=None if end == date.max else end,
            stage=Stage.PUBLISHED,
        )
        for key, known in periods.items()
        for start, end in merged_days(known)
    )
    # Never overwritten: an administrator can change these.
    CoveragePolicy.objects.get_or_create(domain=DOMAIN, capability="open_profile", granularity="")
    SourceRule.objects.get_or_create(
        dataset=dataset,
        domain=DOMAIN,
        subject_kind=KIND,
        subject_key="",
        defaults={"authority": authority, "support": support},
    )
    return dataset


def merged_days(periods):
    merged = []
    for start, end in sorted(periods):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(merged[-1][1], end)
        else:
            merged.append((start, end))
    return merged
