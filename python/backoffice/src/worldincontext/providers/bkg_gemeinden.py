"""The municipalities of Germany since 1998: outlines from the BKG, changes from Destatis.

Destatis lists every merger, split and change of key, with its date. The outlines come from a few
editions of the BKG. Between two of them, a municipality that grew has the outline of the parts it
was made of. Only the transfers of a significant share of a municipality are drawn.
"""

import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

import openpyxl
from data_bridge import DataProvider, Rejection

from worldincontext.geography.borders.divisions import Statement, division_records
from worldincontext.geography.borders.records import KnownTerritory

from .bkg import BkgProvider
from .files import download_all, download_text
from .layers import surface, zipped_layer
from .rewind import unite
from .simplify import simplify_together

#: The first day described. The oldest edition does not have the changes of this day yet.
SINCE = date(1998, 1, 1)
_EDITIONS = "https://daten.gdz.bkg.bund.de/produkte/vg/vg250_ebenen_0101/"
#: EPSG codes of UTM 32N, with the number of the zone before the coordinates or not.
_WITH_ZONE, _UTM = 4647, 25832
_LATEST = ("utm32s", _UTM, "utf-8")
#: Editions besides the latest one: name of the file, coordinate system and encoding.
_FORMER_EDITIONS = {
    1998: ("utm32w", _WITH_ZONE, "utf-8"),
    2005: ("utm32w", _WITH_ZONE, "latin-1"),
    2010: ("utm32w", _WITH_ZONE, "latin-1"),
    2018: _LATEST,
}
_CHANGES = (
    "https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/"
    "Namens-Grenz-Aenderung/"
)
_SHAPES = re.compile(r"(?i)(^|/)vg250_?gem\.shp$")
#: In metres.
_TOLERANCE = 60
#: A transfer smaller than this share of both municipalities is not drawn.
_SIGNIFICANT = 0.05
#: Kinds of change, in the files of Destatis.
_DISSOLVED, _TRANSFER, _NEW_KEY, _NEW_NAME = "1234"
#: The land outside of any municipality has one key for each district in these files.
_UNINCORPORATED = "444"


class BkgGemeindenProvider(DataProvider):
    name = "bkg_gemeinden"
    display_name = "BKG, VG250 ; Destatis, Gebietsänderungen"
    site_url = BkgProvider.site_url
    documentation_url = "https://sgx.geodatenzentrum.de/web_public/gdz/dokumentation/deu/vg250.pdf"
    publisher = f"{BkgProvider.publisher} ; Statistisches Bundesamt (Destatis)"
    license = BkgProvider.license
    license_url = BkgProvider.license_url
    dataset_version = "VG250, 1998 to the latest edition"
    dataset_url = _EDITIONS
    citation = (
        "© BKG (2026) CC BY 4.0, https://www.bkg.bund.de, "
        "https://creativecommons.org/licenses/by/4.0/, Datenquellen: "
        "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_vg_nuts.pdf "
        "(VG250, simplified, former limits rebuilt from the municipalities) ; Statistisches "
        "Bundesamt (Destatis), Gebietsänderungen, Datenlizenz Deutschland – Namensnennung – "
        "Version 2.0"
    )

    def fetch(self, dataset, path):
        latest = max(map(int, re.findall(r'href="(\d{4})/"', download_text(dataset.url))))
        editions = _FORMER_EDITIONS | {latest: _LATEST}
        files = {
            f"vg250-{year}.zip": f"{dataset.url}{year}/vg250_01-01.{system}.shape.ebenen.zip"
            for year, (system, _, _) in editions.items()
        }
        pages = re.findall(
            r"Namens-Grenz-Aenderung/((\d{4})[\w-]*)\.html",
            download_text(f"{_CHANGES}namens-grenz-aenderung.html"),
        )
        files |= {
            f"changes-{page}.xlsx": f"{_CHANGES}{page}.xlsx?__blob=publicationFile"
            for page, year in sorted(set(pages))
            if int(year) >= SINCE.year
        }
        return download_all(files, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            changes = set()
            for name in names:
                if name.startswith("changes-"):
                    with archive.open(name) as file:
                        changes |= set(_read_changes(file))
            years = sorted(int(name[6:10]) for name in names if name.startswith("vg250-"))
        editions = [_Edition(year, _read_edition(path, year)) for year in years]
        gemeinden = _Gemeinden(editions)
        gemeinden.go_back(changes)
        yield from gemeinden.records()


@dataclass(frozen=True)
class _Change:
    day: date
    #: Among the kinds above: a change can be of several kinds.
    kinds: frozenset[str]
    old_key: str
    old_name: str
    new_key: str
    new_name: str
    #: In square metres, or None if no land changes hands.
    area: float | None


def _read_changes(file):
    for sheet in openpyxl.load_workbook(file, read_only=True, data_only=True).worksheets:
        square_metres = 1
        for row in sheet.iter_rows(values_only=True, max_col=13):
            row = [str(value).strip() if value is not None else "" for value in row] + [""] * 13
            if any(value.replace("\n", " ") == "Fläche ha" for value in row):
                square_metres = 10_000
            if row[1] != "Gemeinde" or not (row[3].isdigit() and row[9].isdigit()):
                continue
            # The day on which it became law, or else the one used by the statistics.
            day = _read_day(row[11]) or _read_day(row[12])
            if day is None:
                raise ValueError(f"No date for the change {row[0]} of {row[4]}.")
            yield _Change(
                day=day,
                kinds=frozenset(re.findall(r"\d", row[5])),
                old_key=row[3],
                old_name=_plain(row[4]),
                new_key=row[9],
                new_name=_plain(row[10]),
                area=float(row[6]) * square_metres if row[6] else None,
            )


def _read_day(text):
    if found := re.match(r"\d{4}-\d\d-\d\d", text):
        return date.fromisoformat(found[0])
    if re.fullmatch(r"\d\d?\.\d\d?\.\d{4}", text):
        return datetime.strptime(text, "%d.%m.%Y").date()
    return None


def _plain(name):
    """The name without the title that follows it, as in "Darmstadt, Wissenschaftsstadt"."""
    return name.partition(",")[0].strip()


def _read_edition(path, year):
    """The (name, outline, area in square metres) of the municipalities, by key."""
    _, srid, encoding = _FORMER_EDITIONS.get(year, _LATEST)
    with zipped_layer(path, _SHAPES, archived_in=f"vg250-{year}.zip", encoding=encoding) as layer:
        key = "AGS" if "AGS" in layer.fields else "KEY"
        with_water = "GF" in layer.fields
        found = defaultdict(list)
        for feature in layer:
            # The parts of the sea and of the Lake Constance belong to no district.
            if (with_water and feature.get("GF") != 4) or feature.get(key)[2:5] == "000":
                continue
            name = feature.get("GEN")
            if not name.endswith("(Wasserfläche)"):
                found[feature.get(key), name].append(surface(feature))
    shapes = [unite(parts) for parts in found.values()]
    edition = {}
    for (code, name), outline in zip(found, simplify_together(shapes, _TOLERANCE), strict=True):
        area = outline.area
        outline.srid = srid
        outline.transform(4326)
        edition[code] = (name, outline, area)
    return edition


@dataclass(frozen=True)
class _Edition:
    year: int
    gemeinden: dict

    @property
    def day(self):
        return date(self.year, 1, 1)


@dataclass
class _Gemeinde:
    identity: str
    #: (first day, day after the last one or None, key, name), from the latest to the oldest.
    spans: list = field(default_factory=list)
    #: Days on which its outline changed.
    redrawn: set = field(default_factory=set)
    #: (day, municipality, whether it became a part of others too) for those it absorbed.
    absorbed: list = field(default_factory=list)

    def key_on(self, day):
        for start, end, key, _ in self.spans:
            if start <= day and (end is None or day < end):
                return key
        return None


class _Gemeinden:
    def __init__(self, editions):
        self.editions = editions
        latest = editions[-1]
        self.all = {key: _Gemeinde(key) for key in latest.gemeinden}
        #: By key, on the day reached so far: municipality, end of the span and name.
        self.now = {
            key: (self.all[key], None, name) for key, (name, _, _) in latest.gemeinden.items()
        }
        self.outlines = {}

    def go_back(self, changes):
        days = defaultdict(list)
        for change in changes:
            if SINCE < change.day <= self.editions[-1].day:
                days[change.day].append(change)
            elif change.day == SINCE and _DISSOLVED in change.kinds:
                self.editions[0].gemeinden.pop(change.old_key, None)
        self._find_unincorporated(days)
        #: The first day on which something is known of each key.
        self.first_seen = {}
        for edition in self.editions:
            for key in edition.gemeinden:
                self.first_seen.setdefault(key, SINCE if edition.year == SINCE.year else None)
        for day in sorted(days):
            for change in days[day]:
                if change.old_key != change.new_key:
                    if self.first_seen.get(change.new_key) is None:
                        self.first_seen[change.new_key] = day
        for day in sorted(days, reverse=True):
            self._undo(day, days[day])
        for key in list(self.now):
            self._close(key, SINCE)

    def _find_unincorporated(self, days):
        """Name the forests and lakes that the changes only know by their district and area.

        The day is the one of the next edition, that no longer has them, if no area matches.
        """
        for edition, following in zip(self.editions, self.editions[1:], strict=False):
            listed = {change.old_key for changes in days.values() for change in changes}
            for key in edition.gemeinden.keys() - following.gemeinden.keys() - listed:
                name, outline, area = edition.gemeinden[key]
                found = [
                    change
                    for day, changes in days.items()
                    if edition.day < day <= following.day
                    for change in changes
                    if change.old_key == key[:5] + _UNINCORPORATED
                    and _DISSOLVED in change.kinds
                    and change.area
                    and abs(change.area - area) < _SIGNIFICANT * area
                ]
                day = found[0].day if found else following.day
                days[day] += [
                    _Change(day, frozenset({_DISSOLVED}), key, name, other, "", area)
                    for other, (_, shape, _) in following.gemeinden.items()
                    if shape.intersects(outline)
                    and shape.intersection(outline).area > _SIGNIFICANT * outline.area
                ]

    def _undo(self, day, changes):
        dissolved, renumbered, renamed = defaultdict(set), {}, {}
        redrawn = set()
        after = {key: gemeinde for key, (gemeinde, _, _) in self.now.items()}
        kept = {c.old_key for c in changes if c.old_key == c.new_key}
        for change in changes:
            old, new = change.old_key, change.new_key
            if old.endswith(_UNINCORPORATED):
                continue
            if _DISSOLVED in change.kinds and old not in kept:
                dissolved[old, change.old_name].add(new)
            elif _NEW_KEY in change.kinds and old != new:
                renumbered[new] = (old, change.old_name)
            elif _NEW_NAME in change.kinds and change.old_name != change.new_name:
                if self.first_seen.get(old) != day:
                    renamed[old] = change.old_name
            elif old != new and change.area and self._is_significant(change):
                redrawn |= {old, new}
        for key in redrawn & self.now.keys():
            self.now[key][0].redrawn.add(day)
        before = {}
        for new, (old, name) in renumbered.items():
            if new in self.now:
                before[old] = (self._close(new, day), day, name)
        for old, name in renamed.items():
            if old in self.now:
                before[old] = (self._close(old, day), day, name)
        made = defaultdict(list)
        for (old, name), parts in dissolved.items():
            identity = old if old not in self.all else f"{old}-{day}"
            gemeinde = self.all.setdefault(identity, _Gemeinde(identity))
            before[old] = (gemeinde, day, name)
            for new in parts:
                made[new].append((day, gemeinde, len(parts) > 1))
        for new, parts in made.items():
            if new in after:
                after[new].absorbed += parts
                after[new].redrawn.add(day)
        for new in {change.new_key for change in changes} & self.now.keys():
            if self.first_seen.get(new) == day:
                self._close(new, day)
        self.now |= before

    def _is_significant(self, change):
        areas = [
            edition.gemeinden[key][2]
            for key in (change.old_key, change.new_key)
            for edition in self.editions
            if key in edition.gemeinden
        ]
        return bool(areas) and change.area > _SIGNIFICANT * min(areas)

    def _close(self, key, day):
        gemeinde, end, name = self.now.pop(key)
        if end is None or day < end:
            gemeinde.spans.append((day, end, key, name))
        return gemeinde

    def records(self):
        for identity, gemeinde in sorted(self.all.items()):
            if not gemeinde.spans:
                continue
            name = gemeinde.spans[0][3]
            outlines = []
            for start, end in _periods(gemeinde):
                outline = self._outline(gemeinde, start, end)
                if outline is None or outline.empty:
                    yield Rejection(f"gemeinde/{identity}/{start}", f"No outline for {name}.")
                else:
                    outlines.append((start, end, outline))
            yield from division_records(
                f"de/gemeinde/{identity}",
                label=name,
                level=3,
                type="gemeinde",
                outlines=outlines,
                statements=[
                    Statement(
                        start=start,
                        end=end,
                        names={"de": name},
                        codes={"de-ags": key},
                        part_of=(KnownTerritory(scheme="de-ags", code=key[:5]),),
                    )
                    for start, end, key, name in gemeinde.spans
                ],
            )

    def _outline(self, gemeinde, start, end):
        """The outline from one day to another, during which it did not change."""
        if (gemeinde.identity, start) not in self.outlines:
            self.outlines[gemeinde.identity, start] = self._find_outline(gemeinde, start, end)
        return self.outlines[gemeinde.identity, start]

    def _find_outline(self, gemeinde, start, end):
        drawn = [
            (edition.day, edition.gemeinden[key][1])
            for edition in self.editions
            if (key := gemeinde.key_on(edition.day)) in edition.gemeinden
        ]
        inside = [shape for day, shape in drawn if start <= day and (not end or day < end)]
        if inside:
            return inside[-1]
        earlier = [(day, shape) for day, shape in drawn if day < start]
        since, parts = (earlier[-1][0], [earlier[-1][1]]) if earlier else (date.min, [])
        for day, part, shared in gemeinde.absorbed:
            if not since < day <= start:
                continue
            first, last = _periods(part)[0]
            outline = self._outline(part, first, last)
            if outline is None:
                continue
            later = [shape for found, shape in drawn if found >= day]
            if shared and later:
                outline = outline.intersection(later[0])
            parts.append(outline)
        if parts:
            return unite(parts)
        # It only appears in an edition that came after another change.
        return drawn[0][1] if drawn else None


def _periods(gemeinde):
    """The periods without any change of outline, from the latest to the oldest."""
    periods = []
    for start, end, _, _ in gemeinde.spans:
        if periods and periods[-1][0] == end and end not in gemeinde.redrawn:
            periods[-1] = (start, periods[-1][1])
        else:
            periods.append((start, end))
    return [
        period
        for start, end in periods
        for period in _cut(
            start,
            end,
            sorted(day for day in gemeinde.redrawn if start < day and (not end or day < end)),
        )
    ]


def _cut(start, end, days):
    bounds = [start, *days, end]
    return list(zip(bounds, bounds[1:], strict=False))[::-1]
