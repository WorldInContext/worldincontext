"""Those who lead a country, and how to find their career."""

from collections import defaultdict
from datetime import date

from django.db.models import Q
from django_mandates.models import PersonCode, Term
from django_organizationatlas.managers.reference import IDENTIFIER_CATEGORY
from django_organizationatlas.models import OrganizationAtlasPersonData
from django_temporal_core import PartialDate

_ROLES = ("head-of-state", "head-of-government")
_WIKIDATA = "wikidata"


def items_of_leaders(*, in_office: bool, since: date):
    """The Wikidata items of the leaders of countries, now or from ``since`` until now.

    Those whose career comes from a register of their country are left out: it says more.
    """
    terms = Term.objects.current().filter(office__role__key__in=_ROLES)
    now = Q(valid_to_precision=PartialDate.open().precision)
    leaders = _roots(terms.filter(now))
    if not in_office:
        leaders = _roots(terms.filter(valid_to_latest__gt=since)) - leaders
    codes = defaultdict(set)
    rows = PersonCode.objects.values_list("person__same_as_id", "person_id", "scheme__key", "code")
    for root, person, scheme, code in rows.iterator():
        if (root or person) in leaders:
            codes[root or person].add((scheme, code))
    described = _described({scheme for known in codes.values() for scheme, _ in known})
    return {
        code
        for known in codes.values()
        if not known & described
        for scheme, code in known
        if scheme == _WIKIDATA
    }


def _roots(terms):
    rows = terms.values_list("person__same_as_id", "person_id").distinct()
    return {root or person for root, person in rows}


def _described(schemes):
    """The codes that lead to a career already recorded from elsewhere than Wikidata."""
    rows = OrganizationAtlasPersonData.objects.filter(
        data_type__category__name=IDENTIFIER_CATEGORY,
        data_type__data_type__in=schemes - {_WIKIDATA},
    )
    return set(rows.values_list("data_type__data_type", "value"))
