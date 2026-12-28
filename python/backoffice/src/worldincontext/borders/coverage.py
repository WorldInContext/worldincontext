"""Say for which territories and days real borders are recorded."""

from collections import defaultdict
from uuid import UUID

from django_data_bridge.models import RecordedFact
from django_data_coverage.models import CoverageRecord, Dataset, SourceRule, Stage
from django_geography_core.models import GeometryVersion

from .facts import merge, territory_key

DOMAIN = "borders"
SUBJECT = "territory"


def ensure_rule(code, authority, territory_id="", position=0):
    """Give a source its first place. What an administrator changes afterwards is kept."""
    SourceRule.objects.get_or_create(
        dataset=Dataset.objects.get(code=code),
        domain=DOMAIN,
        subject_kind=SUBJECT,
        subject_key=str(territory_id),
        defaults={"authority": authority, "position": position},
    )


def recorded_by(code, model):
    """Primary keys of the versions of ``model`` that a pipeline recorded."""
    prefix = f"{model._meta.model_name}:"
    targets = RecordedFact.objects.filter(pipeline__code=code, target__startswith=prefix)
    return [int(target.removeprefix(prefix)) for target in targets.values_list("target", flat=True)]


def recorded_territories(code, only=""):
    """The UUID of each territory that a pipeline gives, by its identity in the source.

    ``only`` is the identity of the one to look for, if not all of them.
    """
    prefix = territory_key("")
    lookup = {"key": territory_key(only)} if only else {"key__startswith": prefix}
    facts = RecordedFact.objects.filter(pipeline__code=code, **lookup)
    return {
        key.removeprefix(prefix): UUID(target.partition(":")[2])
        for key, target in facts.values_list("key", "target")
    }


def publish_borders(code, name, dataset):
    """Recompute the coverage of a pipeline from its shapes, and return their territories."""
    pks = recorded_by(code, GeometryVersion)
    periods = defaultdict(list)
    for start in range(0, len(pks), 1000):
        shapes = GeometryVersion.objects.current().filter(pk__in=pks[start : start + 1000])
        for shape in shapes.defer("geometry"):
            periods[shape.territory_id].append((shape.valid, None))
    covered, _ = Dataset.objects.update_or_create(
        code=code,
        defaults={
            "name": name,
            "source": dataset.publisher,
            "url": dataset.url,
            "license": dataset.license,
        },
    )
    covered.replace_coverage(
        CoverageRecord(
            domain=DOMAIN,
            subject_kind=SUBJECT,
            subject_key=str(territory_id),
            granularity="outline",
            # Only the days on which the territory certainly has this outline.
            valid_from=valid.start.latest,
            valid_to=valid.end.earliest,
            stage=Stage.PUBLISHED,
        )
        for territory_id, ranges in periods.items()
        for valid, _ in merge(ranges)
        if not valid.end.earliest or valid.start.latest < valid.end.earliest
    )
    return list(periods)
