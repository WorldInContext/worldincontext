"""Give every term a start and an end, without inventing a date."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from data_bridge import Rejection
from django_temporal_core import PartialDate, Precision, TemporalRange

_DAY = timedelta(days=1)
#: Nobody stays in the same ministry longer without a known end: the source forgot it.
_LONGEST_MINISTRY = 12


@dataclass(frozen=True)
class Unusable(Exception):
    reason: str


def settle(records, *, today: date):
    """Yield each record with its period, or a ``Rejection``.

    Records with the same place, role and seat follow one another. This tells when a term with
    no known end was over: when the next person started, at the latest.
    """
    seats = defaultdict(list)
    for record in records:
        seats[record.scheme, record.code, record.role, record.seat].append(record)
    for seat in seats.values():
        dated = sorted((r for r in seat if r.start), key=lambda r: (r.start.earliest, r.key))
        for record in seat:
            try:
                yield record, _period(record, dated, today)
            except Unusable as error:
                yield Rejection(record.key, f"{record.person} ({_place(record)}): {error.reason}")
            except ValueError as error:
                yield Rejection(record.key, f"{record.person} ({_place(record)}): {error}")


def _place(record):
    return record.label or record.code


def _period(record, dated, today):
    if record.start is None:
        raise Unusable("the source does not say when the term started.")
    if record.start.earliest > today:
        raise Unusable("the term starts in the future.")
    following = [r.start for r in dated if r.start.earliest > record.start.latest]
    return TemporalRange(record.start, _end(record, following[0] if following else None, today))


def _end(record, following, today):
    if record.end:
        exact = record.end.precision == Precision.DAY
        if exact and following == PartialDate.day(record.end.earliest + _DAY):
            return following  # The source gives the last day in office, not the first day out.
        return record.end
    # Over when the next one started, and perhaps before: the seat may have been empty.
    limits = [day for day in (following and following.latest, record.ended_by) if day]
    if limits or record.has_ended:
        return between(record.start.earliest + _DAY, min(limits, default=today))
    if record.role == "government-member" and record.start.latest.year < (
        today.year - _LONGEST_MINISTRY
    ):
        raise Unusable("the source gives no end to this old term.")
    return PartialDate.open()


def between(earliest, latest):
    return PartialDate.day(latest) if earliest >= latest else PartialDate.between(earliest, latest)
