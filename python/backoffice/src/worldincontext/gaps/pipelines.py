"""List the territories of the map for which no source has a figure, to know what to look for."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from data_bridge import Fact
from django.db.models import Max, Min
from django.db.models.functions import Coalesce
from django.utils import timezone
from django_data_bridge import Pipeline
from django_data_bridge.pipelines import get_pipelines
from django_data_coverage.gaps import missing_periods
from django_data_coverage.models import CoverageGap, CoverageRecord
from django_geography_core.models import GeometryVersion, Territory
from django_indicators.models import IndicatorDefinition

from worldincontext.geography.borders.setup import LEVELS, REFERENCE
from worldincontext.society.population.pipelines import DIVISION, KIND, LEVEL

#: The maps where a figure of each level is expected, with the first day to look at: before it, no
#: source is imported for most territories, and the list would only say so.
MAPS = (
    (LEVEL, REFERENCE, date(1950, 1, 1)),
    (DIVISION, LEVELS[1], date(1975, 1, 1)),
    (DIVISION, LEVELS[2], date(1975, 1, 1)),
)
#: The borders are dated to the year: a shorter gap is only the doubt on the day they changed.
SHORTEST = timedelta(days=366)
#: The last years of an indicator are often not published yet, for any territory.
#: Two whole years, even leap ones, and until the end of the last day of December.
PUBLICATION_DELAY = timedelta(days=732)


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
        seen = set()
        for domain, perspective, since, published_until in _expected():
            # Puerto Rico is both a country and a division: it is listed once.
            shown = _shown(perspective, since, tomorrow)
            expected = [period for period in shown if (domain, period[0]) not in seen]
            seen |= {(domain, key) for key, _, _ in expected}
            for key, start, end in missing_periods(domain, KIND, expected):
                if end - start < SHORTEST:
                    continue
                if end == tomorrow and published_until <= start > tomorrow - PUBLICATION_DELAY:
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


def optional_indicators():
    """The indicators that many territories never have, such as the floods by the sea."""
    return {
        pipeline.indicator
        for pipeline in get_pipelines().values()
        if hasattr(pipeline, "indicator") and not getattr(pipeline, "is_expected_everywhere", True)
    }


def _expected():
    """Every indicator that all territories should have, the maps to look at, since when, and its
    last day.
    """
    records = CoverageRecord.objects.filter(
        subject_kind=KIND, domain__in=IndicatorDefinition.objects.values("code")
    ).exclude(domain__in=optional_indicators())
    for level, perspective, since in MAPS:
        domains = records.filter(granularity=level).order_by("domain").values_list("domain")
        ends = Max(Coalesce("valid_to", date.max))
        for domain, start, end in domains.annotate(Min("valid_from"), ends=ends):
            yield domain, perspective, max(start or since, since), end


def _shown(perspective, since, until):
    """When each territory is on a map, between two days."""
    periods = defaultdict(list)
    shapes = GeometryVersion.objects.current().filter(perspective__key=perspective)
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
