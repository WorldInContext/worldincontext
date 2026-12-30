"""Compare the sources that validate with the reference, for every domain and territory."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from data_bridge import Fact
from django_data_bridge import Pipeline
from django_data_coverage.models import Role, SourceRule
from django_data_coverage.ranking import SourceRanking
from django_indicators.comparison import Comparison, compare_series
from django_indicators.models import Series, SeriesComparison

from worldincontext.society.population.comparable import SAME_POPULATION

#: Differences up to this share of the reference are not reported.
TOLERANCE = Decimal("0.01")


@dataclass(frozen=True, kw_only=True)
class ComparisonFact:
    reference: int
    other: int
    result: Comparison


class ComparisonSink:
    """Writes ``SeriesComparison`` rows. A result that changed has to be reviewed again."""

    def apply(self, changes, targets):
        written = {}
        gone = [int(targets[key]) for key in changes.withdrawn]
        for start in range(0, len(gone), 500):
            SeriesComparison.objects.filter(pk__in=gone[start : start + 500]).delete()
        for key, fact in (changes.created | changes.updated).items():
            row, _ = SeriesComparison.objects.update_or_create(
                reference_id=fact.reference,
                other_id=fact.other,
                defaults=vars(fact.result) | {"is_reviewed": False},
            )
            written[key] = str(row.pk)
        return written, {}


class SourceComparison(Pipeline):
    code = "source-comparison"
    name = "Écarts entre les sources (calculés)"
    # Another order of preference changes what is compared.
    max_withdrawn_share = 1

    def facts(self, records, dataset):
        # The figures use the codes of the coverage datasets: see publication.py.
        for domain, kind in (
            SourceRule.objects.order_by().values_list("domain", "subject_kind").distinct()
        ):
            codes = SourceRule.objects.filter(domain=domain, subject_kind=kind)
            series = Series.objects.filter(
                subject__kind=kind, source__code__in=codes.values("dataset__code")
            ).select_related("subject", "source", "unit")
            ranking = SourceRanking(domain, kind)
            groups = defaultdict(lambda: defaultdict(list))
            for one in series.order_by("pk"):
                groups[one.indicator_id, one.subject][one.source.code].append(one)
            for (_, subject), sources in groups.items():
                reference, *others = ranking.rank(subject.key, sources)
                for other in others:
                    if other.role == Role.VALIDATION:
                        yield from _compare(sources[reference.code], sources[other.code])

    def get_sink(self):
        return ComparisonSink()


def _compare(references, others):
    for reference in references:
        for other in others:
            if reference.dimensions_key == other.dimensions_key:
                yield Fact(
                    f"{reference.pk}/{other.pk}",
                    ComparisonFact(
                        reference=reference.pk,
                        other=other.pk,
                        result=compare_series(
                            reference,
                            other,
                            tolerance=TOLERANCE,
                            same_population=SAME_POPULATION.get(
                                (reference.population, other.population)
                            ),
                        ),
                    ),
                )
