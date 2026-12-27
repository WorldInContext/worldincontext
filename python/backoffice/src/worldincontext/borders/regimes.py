"""Bring what was attached to a former regime to the state it belongs to.

A database can be older than the list of ``providers.cliopatria``: Zaire was then a territory of
its own. The next import gives its outlines, names and codes to the present state. What did not
come from an import, such as a figure typed in, follows here.
"""

import logging
import uuid

from django.db import IntegrityError, transaction
from django_data_coverage.models import CoverageRecord, SourceRule
from django_indicators.models import Series, Subject

from .coverage import DOMAIN, SUBJECT
from .facts import territory_key

logger = logging.getLogger(__name__)


def follow_states(namespace, states, territories):
    """Move the figures and source rules of the former territories.

    ``states`` gives the state of each former regime, and ``territories`` the UUID of each
    territory that the source gives now. ``namespace`` is the one of the loader. Nothing happens
    once all is in place.
    """
    for former, state in states.items():
        old, new = uuid.uuid5(namespace, territory_key(former)), territories.get(state)
        if new and former not in territories and new != old:
            _move(str(old), str(new))


def _move(old, new):
    mine = {"subject_kind": SUBJECT, "subject_key": old}
    # Those of the borders have just been computed again.
    CoverageRecord.objects.filter(**mine).exclude(domain=DOMAIN).update(subject_key=new)
    _each(SourceRule.objects.filter(**mine), subject_key=new)
    subject = Subject.objects.filter(kind=SUBJECT, key=old).first()
    if subject is None:
        return
    target, _ = Subject.objects.get_or_create(
        kind=SUBJECT, key=new, defaults={"label": subject.label}
    )
    _each(Series.objects.filter(subject=subject), subject=target)
    if not subject.series.exists():
        subject.delete()


def _each(rows, **values):
    """Change the rows one by one: the state may already have the same one."""
    for pk in rows.values_list("pk", flat=True):
        try:
            with transaction.atomic():
                rows.model.objects.filter(pk=pk).update(**values)
        except IntegrityError:
            logger.warning("%s %s: the state already has one", rows.model.__name__, pk)
