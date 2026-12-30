"""What can be opened, for a domain, subjects and a day."""

from dataclasses import dataclass

from django.db.models import TextChoices
from django.utils import timezone

from .models import CoveragePolicy, CoverageRecord, Stage


class Status(TextChoices):
    """The best thing that can be said of a subject, from worst to best."""

    UNAVAILABLE = "unavailable"
    #: A source is known to have the data.
    IDENTIFIED = "identified"
    #: Being fetched, checked or prepared for publication.
    COLLECTING = "collecting"
    #: Published, but only past its expiry.
    STALE = "stale"
    PARTIAL = "partial"
    AVAILABLE = "available"


_RANK = {status: rank for rank, status in enumerate(Status)}


@dataclass(frozen=True)
class Availability:
    status: Status = Status.UNAVAILABLE
    capabilities: frozenset[str] = frozenset()

    def can(self, capability: str) -> bool:
        return capability in self.capabilities


def _status(stage, is_complete, is_stale):
    if stage == Stage.ANNOUNCED:
        return Status.IDENTIFIED
    if stage != Stage.PUBLISHED:
        return Status.COLLECTING
    if is_stale:
        return Status.STALE
    return Status.AVAILABLE if is_complete else Status.PARTIAL


def resolve(
    domain, subject_kind, day, *, subject_keys=None, audiences=(), at=None, using=None
) -> dict[str, Availability]:
    """Availability of each subject on ``day``, in two queries however many there are.

    With ``subject_keys``, every one of them is in the result. Without it, the subjects that
    are absent from the result are unavailable. ``audiences`` are those the user belongs to:
    by default, only public data counts. ``at`` is the instant used to judge staleness, now
    by default.
    """
    at = at or timezone.now()
    records = (
        CoverageRecord.objects.using(using)
        .filter(domain=domain, subject_kind=subject_kind)
        .on(day)
        .visible_to(audiences)
    )
    result = {}
    if subject_keys is not None:
        result = dict.fromkeys(subject_keys, Availability())
        records = records.filter(subject_key__in=list(result))
    policies = list(CoveragePolicy.objects.using(using).filter(domain=domain))
    rows = records.order_by().values_list(
        "subject_key", "granularity", "stage", "is_complete", "expires_at"
    )
    for key, granularity, stage, is_complete, expires_at in rows.distinct():
        is_stale = expires_at is not None and expires_at <= at
        known = result.get(key, Availability())
        granted = {
            policy.capability
            for policy in policies
            if stage == Stage.PUBLISHED
            and policy.granularity in ("", granularity)
            and (is_complete or policy.accepts_partial)
            and (not is_stale or policy.accepts_stale)
        }
        result[key] = Availability(
            max(known.status, _status(stage, is_complete, is_stale), key=_RANK.__getitem__),
            known.capabilities | granted,
        )
    return result
