"""The municipalities of France since 1943: outlines from IGN, changes from Insee.

The outlines are those of the latest edition. Going back in time, each merger is undone with the
outline of the municipality that disappeared: IGN still publishes those that became a part of
another, and the sheets of the land registry often keep the number of the others. When nothing
does, the municipality is set aside, and its land stays in the one that absorbed it. When a
municipality was created and no other changed on that day, nothing says whose land it was: there is
a hole before (about 0.2 % of the country in 1985). The exchanges of parts of a municipality are
not drawn, neither are the former municipalities of Algeria.
"""

import json
import re
import tempfile
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from data_bridge import DataProvider, Rejection, download
from django.contrib.gis.geos import GEOSGeometry

from worldincontext.geography.borders.divisions import Statement, division_records
from worldincontext.geography.borders.records import KnownTerritory

from .files import write_archive
from .ign import IgnProvider, features
from .ign_divisions import SINCE, IgnDivisionsProvider
from .rewind import Rewind, take_away, unite

#: The pipeline that records the departments, and the days on which some of them changed.
_DEPARTEMENTS = "ign-france-divisions"
_PARIS_REFORM = "1968-01-01"
_CODES = "https://api.insee.fr/metadonnees/geo/communes?date=*"
_LAYER = "ADMINEXPRESS-COG-CARTO-PE.{year}"
_SHEETS = "CADASTRALPARCELS.PARCELLAIRE_EXPRESS:feuille"
#: Municipalities asked at once to the land registry, whose addresses have a limited length.
_ASKED_AT_ONCE = 200
_ALGERIA = ("91", "92", "93", "94")
_INDEPENDENCE = "1962-07-05"
#: In square degrees, about 5 hectares, and in degrees, about 100 m.
_CRUMB = 5e-6
_NEAR = 1e-3
#: In degrees, about 30 m: the land registry is far more precise than the limits of IGN.
_TOLERANCE = 3e-4


class IgnCommunesProvider(DataProvider):
    name = "ign_communes"
    display_name = IgnDivisionsProvider.display_name
    site_url = IgnProvider.site_url
    documentation_url = IgnProvider.documentation_url
    publisher = IgnDivisionsProvider.publisher
    license = IgnProvider.license
    license_url = IgnProvider.license_url
    dataset_version = "COG CARTO PE, latest edition"
    dataset_url = IgnProvider.dataset_url
    citation = (
        "IGN, ADMIN EXPRESS COG CARTO PE et Parcellaire Express ; Insee, Code officiel "
        "géographique ; Licence Ouverte 2.0 (former limits rebuilt from the municipalities)"
    )

    def fetch(self, dataset, path):
        with tempfile.TemporaryDirectory() as folder:
            answer = Path(folder) / "answer"
            year = _latest_edition(dataset.url, answer)
            layer = _LAYER.format(year=year)
            communes = features(dataset.url, f"{layer}:commune", answer, sort="code_insee")
            former = features(dataset.url, f"{layer}:commune_associee_ou_deleguee", answer)
            download(_CODES, answer, accept="application/json")
            rows = sorted(
                json.loads(answer.read_bytes()),
                key=lambda row: (row["code"], row["dateCreation"], row["uri"]),
            )
            drawn = {f["properties"]["code_insee"] for f in (*communes, *former)}
            wanted = sorted({row["code"] for row in _of_france(rows)} - drawn)
            sheets = []
            for start in range(0, len(wanted), _ASKED_AT_ONCE):
                only = _in_registry(wanted[start : start + _ASKED_AT_ONCE])
                sheets += features(dataset.url, _SHEETS, answer, only, sort="gid")
        content = {
            "edition": year,
            "codes": rows,
            "communes": communes,
            "former": former,
            "sheets": sheets,
        }
        return write_archive(
            {name: json.dumps(part, ensure_ascii=False) for name, part in content.items()}, path
        )

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            edition = json.loads(archive.read("edition"))
            rows = _of_france(json.loads(archive.read("codes")), date(edition, 1, 1))
            today = _outlines(archive, "communes", lambda p: p["code_insee"])
            former = _outlines(archive, "former", lambda p: p["code_insee"])
            sheets = _outlines(archive, "sheets", _former_code)
        former = {
            code: unite(parts).simplify(_TOLERANCE, preserve_topology=True)
            for code, parts in sheets.items()
        } | {code: unite(parts) for code, parts in former.items()}
        communes = _Communes({code: unite(parts) for code, parts in today.items()}, former)
        yield from communes.go_back(rows)
        yield from communes.records(rows)


def _latest_edition(url, answer):
    query = {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetCapabilities"}
    download(f"{url}?{urlencode(query)}", answer)
    layers = _LAYER.format(year=r"(\d{4})").replace(".", r"\.", 1)
    return max(int(year) for year in re.findall(f"{layers}:commune<", answer.read_text("utf-8")))


def _of_france(rows, day=None):
    """The rows that are not about Algeria, as they were known on ``day``."""
    kept = []
    for row in rows:
        end = row.get("dateSuppression")
        if row["code"].startswith(_ALGERIA) and end == _INDEPENDENCE:
            continue
        if day and row["dateCreation"] > str(day):
            continue
        if day and end and end > str(day):
            row = {name: value for name, value in row.items() if name != "dateSuppression"}
        kept.append(row)
    return kept


def _in_registry(codes):
    by_departement = defaultdict(list)
    for code in codes:
        # Overseas, the number has two digits, and the registry has no former municipality.
        if not code.startswith("97"):
            by_departement[code[:2]].append(f"'{code[2:]}'")
    return " OR ".join(
        f"(code_insee LIKE '{departement}%' AND com_abs IN ({', '.join(numbers)}))"
        for departement, numbers in by_departement.items()
    )


def _former_code(properties):
    return properties["code_insee"][:2] + properties["com_abs"]


def _outlines(archive, name, get_code):
    found = defaultdict(list)
    for feature in json.loads(archive.read(name)):
        if feature["geometry"]:
            shape = GEOSGeometry(json.dumps(feature["geometry"]), srid=4326)
            found[get_code(feature["properties"])].append(shape if shape.valid else shape.buffer(0))
    return found


class _Communes:
    """The municipalities, each designated by its last code.

    One that disappeared can have the last code of another that still exists: the day of its end is
    then in its key too.
    """

    def __init__(self, today, former):
        self.rewind = Rewind(today)
        #: Outlines of those that no longer exist on the day reached so far.
        self.gone = former
        #: For each code of the day reached so far, the municipality it designates.
        self.identity = {code: code for code in today}
        #: (municipality, row of the codes), for the rows that have an outline.
        self.said = []

    def go_back(self, rows):
        """Undo every change, and yield what cannot be drawn."""
        starting, ending = defaultdict(dict), defaultdict(dict)
        for row in rows:
            starting[row["dateCreation"]][row["code"]] = row
            if "dateSuppression" in row:
                ending[row["dateSuppression"]][row["code"]] = row
            elif row["code"] in self.identity:
                self.said.append((row["code"], row))
            else:
                yield Rejection(f"commune/{row['code']}", f"No outline for {row['intitule']}.")
        starting.pop(str(SINCE), None)
        for day in sorted(starting.keys() | ending.keys(), reverse=True):
            yield from self._undo(date.fromisoformat(day), starting[day], ending[day])
        self.history = self.rewind.stop(SINCE)

    def _undo(self, day, after, before):
        self._skip_passages(day, after, before)
        renamed = _same_place(after, before)
        new = [code for code in after if code not in before and code not in renamed.values()]
        old = [code for code in before if code not in after and code not in renamed]
        identity = {}
        for code in before:
            now = renamed.get(code, code)
            if code not in old and now in self.identity:
                identity[code] = self.identity[now]
        # Taken before any change: on this day, codes can pass from one to another.
        appeared = {code: self.identity.pop(code) for code in new if code in self.identity}
        for code in renamed.values():
            self.identity.pop(code, None)
        self.identity |= identity
        holders = [*dict.fromkeys(identity.values()), *appeared.values()]
        taken = {*self.identity.values(), *appeared.values()}
        keys = {
            code: f"{code}-{day}" if code in taken else code for code in old if code in self.gone
        }
        # Only once: before, the same code can be the one of another municipality.
        found = [(key, self.gone.pop(code)) for code, key in keys.items()]
        wrong = self._separate(day, holders, {*identity.values()}, found)
        keys = {code: key for code, key in keys.items() if key not in wrong}
        for code in old:
            if code not in keys:
                name = before[code]["intitule"]
                yield Rejection(
                    f"commune/{code}/{day}",
                    f"No outline for {name}, that disappeared on {day}: its land stays in the "
                    "municipality that absorbed it.",
                )
        self._give_back(day, appeared, [*identity.values(), *keys.values()])
        self.identity |= keys
        for code, row in before.items():
            if code in self.identity:
                self.said.append((self.identity[code], row))

    def _skip_passages(self, day, after, before):
        """Forget the codes given and removed on ``day``.

        A municipality has one if it changes department on the day it is absorbed, and the outline
        is then published with this code.
        """
        passing = [code for code, row in after.items() if row.get("dateSuppression") == str(day)]
        for code in passing:
            name = after.pop(code)["intitule"]
            before.pop(code)
            first = next((c for c in before if before[c]["intitule"] == name), None)
            if first and code in self.gone:
                self.gone.setdefault(first, self.gone.pop(code))

    def _separate(self, day, holders, lasting, found):
        """Take the municipalities that disappeared on ``day`` out of those that hold them.

        Return those that have the outline of the whole holder by mistake: it was already there
        before, since it is one of the ``lasting`` ones.
        """
        now = self.rewind.now
        held, wrong = defaultdict(list), set()
        for code, outline in found:
            inside = outline.point_on_surface
            holder = next((h for h in holders if now[h].contains(inside)), None)
            if holder is None:  # It was absorbed by one that has no outline at that time.
                near = (h for h, shape in now.items() if shape.contains(inside))
                holder = next(near, None)
            held[holder].append((code, outline))
        for holder, parts in held.items():
            for code, outline in parts:
                left = None
                if holder is not None:
                    left, outline = take_away(now[holder], outline, _CRUMB, _NEAR)
                    if left.empty and holder in lasting:
                        wrong.add(code)
                        continue
                    # The holder has the same outline: it is a new code for the same place.
                    self.rewind.before(day, holder, None if left.empty else left)
                self.rewind.before(day, code, outline)
        return wrong

    def _give_back(self, day, appeared, others):
        """The land of those that appeared on ``day`` belonged to another one that changed."""
        now = self.rewind.now
        for code, commune in appeared.items():
            land = now.get(commune)
            if land is None:
                continue
            self.gone[code] = land
            self.rewind.before(day, commune, None)
            around = [other for other in dict.fromkeys(others) if other in now and other != commune]
            touching = [other for other in around if now[other].distance(land) < _NEAR]
            if touching:
                other = max(touching, key=lambda key: _shared(now[key], land))
                self.rewind.before(day, other, unite([now[other], land]))

    def records(self, rows):
        said = defaultdict(list)
        for commune, row in self.said:
            said[commune].append(row)
        for commune, versions in sorted(self.history.items()):
            if commune not in said:
                continue
            named = max(said[commune], key=lambda row: row["dateCreation"])
            yield from division_records(
                f"fr/commune/{commune}",
                label=named["intitule"],
                level=3,
                type="commune",
                outlines=sorted(versions, key=lambda version: version[0]),
                statements=[_statement(row) for row in said[commune]],
            )


def _same_place(after, before):
    """The codes that end on a day, with those that replace them for the same municipality."""
    waiting = defaultdict(list)
    for code, row in after.items():
        if code not in before:
            waiting[row["intitule"]].append(code)
    found = {}
    for code, row in before.items():
        if code in after or not waiting[row["intitule"]]:
            continue
        # The number in the department usually stays when the department changes.
        same = waiting[row["intitule"]]
        same.sort(key=lambda other: other[2:] != code[2:])
        found[code] = same.pop(0)
    return found


def _shared(one, other):
    """The length of the limit that both share, more or less."""
    return one.intersection(other.buffer(_NEAR)).area


def _statement(row):
    end = row.get("dateSuppression")
    return Statement(
        start=date.fromisoformat(row["dateCreation"]),
        end=date.fromisoformat(end) if end else None,
        names={"fr": row["intitule"]},
        codes={"insee-commune": row["code"]},
        part_of=(KnownTerritory(source=_DEPARTEMENTS, key=_departement(row)),),
    )


def _departement(row):
    """The key of the department among the records of ``ign_divisions``."""
    code = row["code"][:3] if row["code"].startswith("97") else row["code"][:2]
    if row["dateCreation"] < _PARIS_REFORM and code in ("75", "78"):
        code = {"75": "75-seine", "78": "78-seine-et-oise"}[code]
    return f"fr/departement/{code}"
