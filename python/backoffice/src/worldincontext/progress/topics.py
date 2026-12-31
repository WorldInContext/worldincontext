"""The figures: one topic for each indicator that readers can see, under its theme."""

from datetime import timedelta

from django.db.models import Count, Max, Min, Q
from django_data_coverage.models import CoverageRecord, Dataset, Stage
from django_indicators.models import IndicatorDisplay
from django_temporal_core.models import Source

from worldincontext.gaps.pipelines import optional_indicators
from worldincontext.progress.collect import YEAR, SourceInfo, TopicInfo

KIND = "territory"


def covered(domains, topic_of):
    """The rows of ``World.entries`` for some domains of the coverage. ``topic_of`` names the topic
    of each one."""
    records = (
        CoverageRecord.objects.visible_to()
        .filter(subject_kind=KIND, stage=Stage.PUBLISHED, domain__in=domains)
        .exclude(dataset__code__in=Source.objects.filter(is_published=False).values("code"))
        .order_by()
        .values_list("domain", "dataset__code", "subject_key")
        .annotate(
            start=Min("valid_from"),
            stop=Max("valid_to"),
            startless=Count("pk", filter=Q(valid_from=None)),
            endless=Count("pk", filter=Q(valid_to=None)),
        )
    )
    for domain, source, key, first, end, no_start, no_end in records.iterator():
        yield (
            topic_of(domain),
            source,
            key,
            None if no_start else first,
            None if no_end else end - timedelta(days=1),
            None,
        )


def datasets_of(domains):
    """The sources of these domains."""
    datasets = Dataset.objects.filter(coverage__domain__in=domains).distinct()
    for dataset in datasets:
        yield SourceInfo(
            code=dataset.code,
            name=dataset.name,
            publisher=dataset.source,
            url=dataset.url,
            license=dataset.license,
        )


def collect(world):
    displays = IndicatorDisplay.objects.filter(is_published=True).select_related("indicator")
    optional = optional_indicators()
    domains = []
    for display in displays:
        code = display.indicator.code
        domains.append(code)
        yield TopicInfo(
            code=topic_of(code),
            name=display.label or display.indicator.name,
            sector=display.theme or "Autres chiffres",
            position=display.position,
            is_expected=code not in optional,
            recent_days=3 * YEAR,
        )
    yield from datasets_of(domains)
    yield from world.entries(covered(domains, topic_of))


def topic_of(indicator):
    return f"indicator:{indicator}"
