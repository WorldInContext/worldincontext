"""The Länder, Bezirke and Kreise of Germany since 1945, published by its mapping agency."""

from datetime import date

from worldincontext.geography.borders.divisions import Statement, division_records
from worldincontext.geography.borders.records import KnownTerritory

from .bkg import STATES, BkgProvider, outlines, period
from .layers import surface, zipped_layer
from .simplify import simplify_together

#: The file describes the districts from the end of the war on.
SINCE = date(1945, 5, 9)
#: In metres.
_TOLERANCE = 200
#: Parts of districts under Belgian, Dutch or Luxembourg administration after the war.
_ABROAD = {"XBE", "XNL", "XLU"}
#: The official key of municipalities exists since 1953, in the Federal Republic only.
_KEY_SINCE = 1953
_WITH_KEY = {"DEU", "XWB"}
_LAND = 2
_EAST_BERLIN = "QQB"


class BkgDivisionsProvider(BkgProvider):
    """The districts, and the Länder or Bezirke that they make up, with exact dates of change."""

    name = "bkg_divisions"
    citation = BkgProvider.citation.replace("districts united", "districts united and simplified")

    def read(self, path):
        with zipped_layer(path, "vg-hist/vg-hist.gpkg", "vg_hist") as layer:
            rows = [_row(feature) for feature in layer if feature.get("STG") not in _ABROAD]
            shapes = [surface(f) for f in layer if f.get("STG") not in _ABROAD]
        with zipped_layer(path, "vg-hist/vg-hist.gpkg", "vg_hist_nam") as layer:
            laender = [_row(feature) for feature in layer if feature.get("ADE") == _LAND]
        kreise, members = {}, {}
        for row, shape in zip(rows, simplify_together(shapes, _TOLERANCE), strict=True):
            district = (row["start"], row["end"], shape)
            kreise.setdefault(row["VGHID"], []).append((row, district))
            members.setdefault(row["VGHID2"], []).append(district)
        for land, districts in sorted(members.items()):
            named = [row for row in laender if row["VGHID"] == land]
            yield from division_records(
                f"de/{land}",
                label=max(named, key=lambda row: row["start"])["GEN"],
                level=1,
                # The key of the Bezirke starts with two Q.
                type="bezirk" if land.startswith("QQ") else "land",
                outlines=_versions(districts),
                statements=[said for row in named for said in (_said(row, 2), *_states(row))],
            )
        for kreis, districts in sorted(kreise.items()):
            yield from division_records(
                f"de/{kreis}",
                label=max((row for row, _ in districts), key=lambda row: row["start"])["GEN"],
                level=2,
                type="kreis",
                outlines=_versions([district for _, district in districts]),
                statements=[_said(row, 5, (f"de/{row['VGHID2']}",)) for row, _ in districts],
            )


def _row(feature):
    row = {name: feature.get(name) for name in ("VGHID", "VGHID2", "STG", "SNS", "SKZ", "GEN")}
    row["start"], row["end"] = period(feature)
    if row["STG"] == "XOB":  # Its district stays attached to the whole Berlin until 1949.
        row["VGHID2"] = _EAST_BERLIN
    return row


def _said(row, digits, part_of=()):
    has_key = row["STG"] in _WITH_KEY and row["SNS"] >= _KEY_SINCE and len(row["SKZ"]) == digits
    return Statement(
        start=row["start"],
        end=row["end"],
        names={"de": row["GEN"]},
        codes={"de-ags": row["SKZ"]} if has_key else {},
        part_of=part_of,
    )


def _states(row):
    """The state that the Land belongs to, since there are two of them."""
    for state in STATES:
        start = max(row["start"], state.since)
        end = min(filter(None, (row["end"], state.until)), default=None)
        if row["STG"] in state.parts and (end is None or start < end):
            yield Statement(start=start, end=end, part_of=(KnownTerritory(**state.identity),))


def _versions(districts):
    """(start, end, outline) for each period without interruption."""
    spans = []
    for start, end, _ in sorted(districts, key=lambda district: district[0]):
        if spans and (spans[-1][1] is None or start <= spans[-1][1]):
            spans[-1][1] = None if None in (end, spans[-1][1]) else max(end, spans[-1][1])
        else:
            spans.append([start, end])
    for start, end in spans:
        inside = [d for d in districts if d[0] >= start and (end is None or d[0] < end)]
        for first, following, outline in outlines(inside, start, end):
            outline.transform(4326)
            yield first, following, outline
