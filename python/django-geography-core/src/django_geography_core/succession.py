"""Find in the shapes which territory took over from which: mergers, splits, absorptions."""

from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.contrib.gis.db.models.functions import Area, Intersection, Transform
from django.db.models import Q
from django_temporal_core import PartialDate

from .models import GeometryVersion

#: World Cylindrical Equal Area, in metres.
_EQUAL_AREA = 6933


@dataclass(frozen=True)
class Takeover:
    """``successor`` holds land that ``predecessor`` held just before one of them changed.

    One of the two appears or disappears on ``on``. The shares are those of the land they have
    in common, in each territory.
    """

    successor: UUID
    predecessor: UUID
    on: PartialDate
    share_of_successor: float
    share_of_predecessor: float


def find_takeovers(
    perspective: str, *, threshold: float = 0.1, ignored: Collection[date] = ()
) -> Iterator[Takeover]:
    """Yield the takeovers visible in the current shapes of ``perspective``, oldest first.

    When a territory appears, those that held at least ``threshold`` of its land the day before
    are its predecessors. When one disappears, those that then hold at least ``threshold`` of
    its land are its successors. Nothing is said when no other territory was, or is, there.

    ``ignored`` are days on which the shapes change because their source does, not the world.

    This describes land, not law: whether a state legally succeeds another is not in its shape.
    """
    shapes = GeometryVersion.objects.current().filter(perspective__key=perspective)
    seen = set()
    for day, bound, territory_id, appears in _events(shapes):
        if day in ignored:
            continue
        before = _just_before(shapes, day)
        after = shapes.as_of(day).filter(~Q(valid_to_earliest=day))
        mine = (after if appears else before).filter(territory=territory_id).first()
        if mine is None:
            continue
        others = before if appears else after
        for other_id, mine_share, other_share in _overlaps(mine, others):
            pair = (territory_id, other_id) if appears else (other_id, territory_id)
            if mine_share < threshold or pair in seen:
                continue
            seen.add(pair)
            shares = (mine_share, other_share) if appears else (other_share, mine_share)
            yield Takeover(*pair, bound, *shares)


def _just_before(shapes, day):
    return shapes.filter(
        Q(valid_from_earliest=None) | Q(valid_from_earliest__lt=day),
        Q(valid_to_earliest=None) | Q(valid_to_earliest__gte=day),
    )


def _events(shapes):
    """(day, bound, territory, appears) for each gap between the shapes of a territory."""
    periods = {}
    ordered = shapes.exclude(valid_from_precision="unknown").order_by("territory_id")
    for shape in ordered.defer("geometry"):
        periods.setdefault(shape.territory_id, []).append(shape.valid)
    events = []
    for territory_id, ranges in periods.items():
        starts = {valid.start.earliest: valid.start for valid in ranges if valid.start.earliest}
        ends = {valid.end.earliest: valid.end for valid in ranges if valid.end.earliest}
        events += [(d, starts[d], territory_id, True) for d in starts.keys() - ends.keys()]
        events += [(d, ends[d], territory_id, False) for d in ends.keys() - starts.keys()]
    return sorted(events, key=lambda event: (event[0], str(event[2])))


def _overlaps(mine, others):
    """(territory, share of ``mine``, share of the other), for the shapes that overlap."""

    def area(shape):
        return Area(Transform(shape, _EQUAL_AREA))

    size = GeometryVersion.objects.filter(pk=mine.pk).values_list(area("geometry"))[0][0].sq_m
    rows = (
        others.exclude(territory=mine.territory_id)
        .filter(geometry__intersects=mine.geometry)
        .annotate(common=area(Intersection("geometry", mine.geometry)), size=area("geometry"))
        .order_by("pk")
        .values_list("territory_id", "common", "size")
    )
    for territory_id, common, other_size in rows:
        if size and other_size.sq_m:  # A point covers no land.
            yield territory_id, common.sq_m / size, common.sq_m / other_size.sq_m
