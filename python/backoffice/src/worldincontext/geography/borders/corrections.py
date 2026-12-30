"""States that Cliopatria forgets for some years, or draws inside another one.

Each correction says which state, when and why, with a page to check it. The rule for adding one
is that the state was a member of the United Nations during all these years, while its outline is
missing. Nothing is drawn by hand: the outline is the one that Cliopatria itself gives the state
just before or after, and the state that covered it is drawn without this land.

The justification travels with each outline: the map shows it among its sources.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.contrib.gis.db.models.functions import Intersection
from django.contrib.gis.geos import MultiPolygon, Polygon
from django_geography_core.models import GeometryVersion, TerritoryCode
from django_temporal_core import PartialDate, TemporalRange

from .facts import UnusableShape, intersect, subtract

_UN_MEMBERS = "https://research.un.org/en/unmembers/founders"
#: Share of its land from which another territory is said to cover a state.
_COVERS = 0.9
#: In square degrees, about 100 km2. The two outlines do not follow each other exactly: what is
#: left along the common border is not land of the other state.
_SLIVER = 0.01
#: In degrees: a small island further than this is no sliver.
_TOUCHES = 1e-6


class OutlineMissing(Exception):
    pass


@dataclass(frozen=True, kw_only=True)
class Correction:
    label: str
    wikidata: str
    #: First year without the outline, and first year with it again.
    since: int
    until: int
    #: A day on which Cliopatria draws the state.
    outline_on: date
    #: What the map showed instead, and why it is not followed.
    reason: str
    reference: str = _UN_MEMBERS

    @property
    def valid(self):
        return TemporalRange(PartialDate.year(self.since), PartialDate.year(self.until))

    def source(self):
        return (
            f"WorldInContext correction, {self.label} {self.since}-{self.until}: {self.reason} "
            f"Outline of {self.outline_on.year} from Cliopatria (CC BY 4.0), {self.reference}"
        )


CORRECTIONS = (
    Correction(
        label="Czechoslovakia",
        wikidata="Q33946",
        since=1969,
        until=1991,
        outline_on=date(1968, 1, 1),
        reason="drawn inside the USSR by Cliopatria, but a member of the United Nations.",
    ),
    Correction(
        label="El Salvador",
        wikidata="Q792",
        since=1979,
        until=1992,
        outline_on=date(1978, 1, 1),
        reason="missing from Cliopatria, but a member of the United Nations.",
    ),
    Correction(
        label="Iraq",
        wikidata="Q796",
        since=2006,
        until=2014,
        outline_on=date(2015, 1, 1),
        reason="drawn inside the United States by Cliopatria, but a member of the United Nations.",
    ),
)


@dataclass(frozen=True)
class CorrectedOutline:
    territory: UUID
    valid: TemporalRange
    geometry: bytes


def correct(correction, perspective):
    """Yield the outline that is missing, then those of the states that covered it.

    Nothing if ``perspective`` now draws the state during the whole period.
    """
    shapes = GeometryVersion.objects.current().filter(perspective__key=perspective)
    codes = TerritoryCode.objects.current().filter(scheme__key="wikidata", code=correction.wikidata)
    model = (
        shapes.as_of(correction.outline_on)
        .filter(territory__in=codes.values("territory"))
        .order_by("pk")
        .first()
    )
    if model is None:
        raise OutlineMissing(
            f"{correction.label} ({correction.wikidata}) has no outline on "
            f"{correction.outline_on}: the source has changed, so review this correction."
        )
    drawn = [shape.valid for shape in shapes.filter(territory=model.territory_id)]
    missing = subtract(correction.valid, drawn)
    for valid in missing:
        yield CorrectedOutline(model.territory_id, valid, bytes(model.geometry.wkb))
    others = (
        shapes.exclude(territory=model.territory_id)
        .filter(geometry__intersects=model.geometry)
        .annotate(common=Intersection("geometry", model.geometry))
        .order_by("valid_from_earliest", "pk")
    )
    for other in others:
        for period in missing:
            valid = intersect(other.valid, period)
            if valid and other.common.area >= _COVERS * model.geometry.area:
                yield CorrectedOutline(
                    other.territory_id, valid, _without(other.geometry, model.geometry)
                )


def _without(outline, land):
    left = outline.difference(land)
    kept = [
        part
        for part in ([left] if isinstance(left, Polygon) else left)
        if isinstance(part, Polygon) and (part.area >= _SLIVER or part.distance(land) > _TOUCHES)
    ]
    if not kept:
        raise UnusableShape("Nothing is left of the state that covered it.")
    return bytes(MultiPolygon(kept, srid=outline.srid).wkb)
