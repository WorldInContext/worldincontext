"""The districts of Germany since 1945, published by its mapping agency."""

import json
from dataclasses import dataclass
from datetime import date, timedelta

from data_bridge import DataProvider
from django.contrib.gis.geos import GeometryCollection, Polygon
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders.records import OfficialOutline

from .layers import surface, zipped_layer

_SEPARATION = date(1949, 10, 7)
_REUNIFICATION = date(1990, 10, 3)
_STILL_VALID = 99991231
#: In m2. Below it, only the drawing of the districts moved, not the border.
_SAME_LAND = 10_000


@dataclass(frozen=True)
class _State:
    #: Values of the column STG, the part of Germany a district belongs to.
    parts: frozenset[str]
    since: date
    until: date | None
    identity: dict[str, str]


#: The file does not separate the two states before the foundation of the second one. The other
#: values of STG are districts under Belgian, Dutch, Luxembourg or Saar administration: Germany
#: only had them back on the day they become DEU.
STATES = (
    # With West Berlin.
    _State(frozenset({"DEU", "XWB"}), _SEPARATION, _REUNIFICATION, {"wikidata": "Q713750"}),
    # With East Berlin.
    _State(frozenset({"DDR", "XOB"}), _SEPARATION, _REUNIFICATION, {"wikidata": "Q16957"}),
    _State(frozenset({"DEU"}), _REUNIFICATION, None, {"country": "DEU"}),
)


class BkgProvider(DataProvider):
    """The outlines of the two German states, then of Germany, with exact dates of change."""

    name = "bkg"
    display_name = "BKG, VG-Hist"
    site_url = "https://www.bkg.bund.de"
    documentation_url = (
        "https://sgx.geodatenzentrum.de/web_public/gdz/dokumentation/deu/vg-hist.pdf"
    )
    publisher = "Bundesamt für Kartographie und Geodäsie (BKG)"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_version = "VG-Hist 2026"
    dataset_url = (
        "https://daten.gdz.bkg.bund.de/produkte/vg/vg-hist/2026/vg-hist.lamge.gpkg.gesamt.zip"
    )
    dataset_sha256 = "25665e512dfd90eb68808f4403b08209d76a85b37c19bfeb8683692f5f33916c"
    # The wording is the one that the BKG asks for, followed by what we changed.
    citation = (
        "© BKG (2026) CC BY 4.0, https://www.bkg.bund.de, "
        "https://creativecommons.org/licenses/by/4.0/, Datenquellen: "
        "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg-hist.pdf "
        "(VG-Hist, districts united)"
    )

    def read(self, path):
        with zipped_layer(path, "vg-hist/vg-hist.gpkg", "vg_hist") as districts:
            rows = [
                (district.get("STG"), *period(district), surface(district))
                for district in districts
                if district.get("END_INT") >= int(f"{_SEPARATION:%Y%m%d}")
            ]
        for state in STATES:
            districts = [row[1:] for row in rows if row[0] in state.parts]
            for start, end, outline in outlines(districts, state.since, state.until):
                outline.transform(4326)
                yield OfficialOutline(
                    **state.identity,
                    valid=TemporalRange(
                        PartialDate.day(start), PartialDate.day(end) if end else PartialDate.open()
                    ),
                    parts=(json.loads(outline.geojson),),
                )


def period(district):
    """First day, and first day after the last one: the file gives the last day."""
    # 1111-01-01 means "before 1945".
    last = district.get("END_INT")
    end = None if last == _STILL_VALID else _day(last) + timedelta(days=1)
    return _day(district.get("BEG_INT")), end


def _day(number):
    return date(number // 10000, number // 100 % 100, number % 100)


def outlines(districts, since, until):
    """(start, end, outline) each time the land covered by the districts changes.

    Most reforms only move the limits between districts: comparing the land that the changed
    districts covered before and after is enough to tell.
    """
    days = {day for start, end, _ in districts for day in (start, end) if day}
    starts = [since]
    for day in sorted(day for day in days if day > since and (until is None or day < until)):
        after = unite_all(shape for start, _, shape in districts if start == day)
        before = unite_all(shape for _, end, shape in districts if end == day)
        if after.sym_difference(before).area > _SAME_LAND:
            starts.append(day)
    for start, end in zip(starts, [*starts[1:], until], strict=True):
        yield (
            start,
            end,
            unite_all(
                shape
                for first, following, shape in districts
                if first <= start and (following is None or following > start)
            ),
        )


def unite_all(shapes):
    shapes = list(shapes)
    if not shapes:
        return Polygon()
    return GeometryCollection(*shapes, srid=shapes[0].srid).unary_union
