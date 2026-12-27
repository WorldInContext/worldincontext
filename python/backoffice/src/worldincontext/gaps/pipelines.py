"""List the territories of the map for which no source has a figure, to know what to look for."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from data_bridge import Fact
from django.db.models import Min
from django.utils import timezone
from django_data_bridge import Pipeline
from django_data_coverage.gaps import missing_periods
from django_data_coverage.models import CoverageGap, CoverageRecord
from django_geography_core.models import GeometryVersion, Territory
from django_indicators.models import IndicatorDefinition

from worldincontext.population.pipelines import KIND, LEVEL

PERSPECTIVE = "reference"
#: The first day to look at: before it, no source is imported for most countries, and the list
#: would only say so.
SINCE = date(1950, 1, 1)
#: The borders are dated to the year: a shorter gap is only the doubt on the day they changed.
SHORTEST = timedelta(days=366)


@dataclass(frozen=True, kw_only=True)
class GapFact:
    domain: str
    subject_kind: str
    subject_key: str
    label: str
    valid_from: date
    valid_to: date | None


class GapSink:
    def apply(self, changes, targets):
        gone = [int(targets[key]) for key in changes.withdrawn]
        for start in range(0, len(gone), 500):
            CoverageGap.objects.filter(pk__in=gone[start : start + 500]).delete()
        written = {}
        for key, fact in changes.created.items():
            written[key] = str(CoverageGap.objects.create(**vars(fact)).pk)
        for key, fact in changes.updated.items():
            CoverageGap.objects.filter(pk=int(targets[key])).update(**vars(fact))
            written[key] = targets[key]
        return written, {}


class MissingData(Pipeline):
    code = "missing-data"
    name = "Données manquantes (calculées)"
    needs = ("natural-earth",)
    # Everything can be found at once.
    max_withdrawn_share = 1

    def facts(self, records, dataset):
        tomorrow = timezone.localdate() + timedelta(days=1)
        labels = {str(pk): label for pk, label in Territory.objects.values_list("pk", "label")}
        for domain, since in _expected():
            expected = list(_shown(since, tomorrow))
            for key, start, end in missing_periods(domain, KIND, expected, granularity=LEVEL):
                if end - start < SHORTEST:
                    continue
                yield Fact(
                    f"{domain}/{key}/{start}",
                    GapFact(
                        domain=domain,
                        subject_kind=KIND,
                        subject_key=key,
                        label=labels[key],
                        valid_from=start,
                        # Otherwise it would change every day.
                        valid_to=None if end == tomorrow else end,
                    ),
                )

    def get_sink(self):
        return GapSink()


def _expected():
    """Every indicator with figures, and the first day to look for them."""
    records = CoverageRecord.objects.filter(
        subject_kind=KIND, granularity=LEVEL, domain__in=IndicatorDefinition.objects.values("code")
    )
    starts = records.order_by("domain").values_list("domain").annotate(Min("valid_from"))
    for domain, start in starts:
        yield domain, max(start or SINCE, SINCE)


def _shown(since, until):
    """When each territory is on the map, between two days."""
    periods = defaultdict(list)
    shapes = GeometryVersion.objects.current().filter(perspective__key=PERSPECTIVE)
    for key, start, end in shapes.values_list(
        "territory_id", "valid_from_earliest", "valid_to_latest"
    ):
        start, end = max(start or since, since), min(end or until, until)
        if start < end:
            periods[str(key)].append((start, end))
    for key, ranges in periods.items():
        first, last = None, None
        for start, end in sorted(ranges):
            if last and start <= last:
                last = max(last, end)
                continue
            if last:
                yield key, first, last
            first, last = start, end
        yield key, first, last
