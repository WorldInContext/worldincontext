"""Say when a flag is enough to open the profile of a territory."""

from collections import defaultdict
from datetime import date

from django_data_coverage.models import CoveragePolicy, CoverageRecord, Dataset, Stage
from django_geography_core.models import EmblemImage, EmblemKind, TerritoryEmblem

from worldincontext.politics.government.publication import KIND, merged_days

DOMAIN = "emblems"


def publish(code, provider):
    """Recompute the days with a flag, from those that have dates and an image.

    A flag without dates would open a territory in every century: it is only shown on the profiles
    that something else opens.
    """
    dataset, _ = Dataset.objects.update_or_create(
        code=code,
        defaults={
            "name": provider.citation[:200],
            "source": provider.publisher,
            "url": provider.site_url,
            "license": provider.license,
        },
    )
    flags = TerritoryEmblem.objects.current().filter(
        kind=EmblemKind.FLAG,
        valid_from_earliest__isnull=False,
        image__in=EmblemImage.objects.values("key"),
    )
    periods = defaultdict(list)
    for territory, start, end in flags.values_list(
        "territory_id", "valid_from_earliest", "valid_to_latest"
    ).exclude(valid_to_precision="unknown"):
        periods[territory].append((start, end or date.max))
    dataset.replace_coverage(
        CoverageRecord(
            domain=DOMAIN,
            subject_kind=KIND,
            subject_key=str(territory),
            valid_from=start,
            valid_to=None if end == date.max else end,
            stage=Stage.PUBLISHED,
        )
        for territory, known in periods.items()
        for start, end in merged_days(known)
    )
    # Never overwritten: an administrator can change it.
    CoveragePolicy.objects.get_or_create(domain=DOMAIN, capability="open_profile", granularity="")
