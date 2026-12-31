"""Say for which places and days a source knows who governs."""

from django.db import transaction
from django_data_coverage.models import CoveragePolicy, SourceRule
from django_mandates.models import Term

from worldincontext.publication import cover, dataset_of
from worldincontext.territories import KIND

DOMAIN = "government"


@transaction.atomic
def publish(source, *, authority, support):
    """Recompute the coverage of ``source``, which has the code of its dataset.

    Unlike figures, a term also counts on the days when it is only possible: the answer then
    says that it is not certain.
    """
    dataset = dataset_of(source)
    terms = Term.objects.current().filter(source=source, office__subject_kind=KIND)
    periods = terms.values_list("office__subject_key", "valid_from_earliest", "valid_to_latest")
    cover(dataset, DOMAIN, periods.iterator())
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
