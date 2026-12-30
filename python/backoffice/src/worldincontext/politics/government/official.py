"""End the terms that another source left open, when an official one names the next person."""

from datetime import timedelta

from django_data_coverage.models import Authority, SourceRule
from django_mandates.models import Term
from django_mandates.names import name_words, same_name
from django_temporal_core import PartialDate, TemporalRange

from .publication import DOMAIN
from .timeline import between


def in_office_officially():
    """Who holds each office alone now, and since when, by role and subject."""
    rules = SourceRule.objects.filter(domain=DOMAIN, authority=Authority.OFFICIAL)
    terms = Term.objects.current().filter(
        source__code__in=set(rules.values_list("dataset__code", flat=True)),
        valid_to_precision=PartialDate.open().precision,
        office__is_shared=False,
    )
    return {
        (term.office.role.key, term.office.subject_key): (
            name_words(term.person.name),
            term.valid.start,
        )
        for term in terms.select_related("office__role", "person").iterator()
    }


def ended_by(successor, person, valid):
    """``valid``, with an end if it had none and the official ``successor`` came later."""
    words, start = successor
    if (
        valid.end != PartialDate.open()
        or valid.start.latest >= start.earliest
        or same_name(name_words(person), words)
    ):
        return valid
    # Perhaps before: someone else may have been in office between the two.
    first = valid.start.earliest + timedelta(days=1)
    return TemporalRange(valid.start, between(first, start.latest))
