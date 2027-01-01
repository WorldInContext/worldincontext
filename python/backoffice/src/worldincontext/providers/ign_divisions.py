"""The regions and departments of France: outlines from its mapping agency, changes from Insee.

The outlines are those of today. Going back in time, each municipality that changed department
returns to the former one, on the day given by Insee. A municipality that no longer exists comes
from the former municipalities of IGN, or from the land registry. The few exchanges of parts of a
municipality are not drawn, neither are the former departments of Algeria.
"""

import hashlib
import json
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from data_bridge import DataProvider
from django.contrib.gis.geos import GEOSGeometry

from worldincontext.geography.borders.divisions import Statement, division_records
from worldincontext.geography.borders.records import KnownTerritory
from worldincontext.geography.borders.setup import AUTHORITIES

from .ign import IgnProvider, features
from .rewind import Rewind, take_away, unite

#: The official codes start on this day.
SINCE = date(1943, 1, 1)
_EDITION = "ADMINEXPRESS-COG-CARTO-PE.2026"
_DEPARTEMENTS = f"{_EDITION}:departement"
_COMMUNES = f"{_EDITION}:commune"
_FORMER_COMMUNES = f"{_EDITION}:commune_associee_ou_deleguee"
_AUTHORITIES = f"{_EDITION}:collectivite_territoriale"
_SHEETS = "CADASTRALPARCELS.PARCELLAIRE_EXPRESS:feuille"
_REGISTRY = "CADASTRALPARCELS.PARCELLAIRE_EXPRESS:commune"
#: In square degrees, about half a square kilometre.
_CRUMB = 5e-5
#: In degrees, about 100 m: what the limits of IGN neglect at this scale.
_NEAR = 1e-3
_FRANCE = KnownTerritory(country="FRA")

#: Municipalities of the former department of Seine, by their number in the present one.
_SEINE = {
    "92": "02 04 07 09 12 14 19 20 23 24 25 26 32 35 36 40 44 46 49 50 51 60 62 71 73 75 78",
    # Pierrefitte-sur-Seine is now in 93066, Saint-Denis.
    "93": "01 06 08 10 13 27 29 30 31 39 45 48 53 55 57 61 63 64 66 70 72 77 79",
    "94": "02 03 11 15 16 17 18 21 22 28 33 34 37 38 41 42 43 46 52 54 58 65 67 68 69 73 76 80 81",
}
_SEINE_COMMUNES = tuple(
    f"{departement}0{number}"
    for departement, numbers in _SEINE.items()
    for number in numbers.split()
)
_FROM_AIN = ("69278", "69284", "69286", "69292", "69293")
_FROM_ISERE = tuple(
    str(code) for code in range(69270, 69299) if str(code) not in {*_FROM_AIN, "69274"}
)
#: (day, former department, new one, layer, codes in this layer), from the latest to the oldest.
#: From the API of the official codes, https://api.insee.fr/metadonnees/geo.
_TRANSFERS = (
    (date(2018, 1, 1), "49", "44", _FORMER_COMMUNES, ("44225",)),
    (date(2018, 1, 1), "14", "50", _SHEETS, ("50592/649",)),  # Pont-Farcy
    (date(2016, 12, 31), "02", "51", _FORMER_COMMUNES, ("51664",)),
    (date(2015, 12, 31), "44", "49", _FORMER_COMMUNES, ("49382",)),
    # Saint-Barthélemy and Saint-Martin became collectivities.
    (date(2007, 2, 23), "971", None, _REGISTRY, ("97701", "97801")),
    (date(1997, 1, 1), "55", "54", _COMMUNES, ("54602",)),
    (date(1975, 1, 1), "51", "52", _FORMER_COMMUNES, ("51494",)),
    (date(1974, 11, 1), "28", "91", _SHEETS, ("91016/950",)),  # Dommerville
    (date(1974, 7, 1), "52", "70", _FORMER_COMMUNES, ("52210",)),
    (date(1974, 6, 1), "39", "25", _FORMER_COMMUNES, ("39012",)),
    (date(1974, 1, 1), "80", "62", _SHEETS, ("62881/950",)),  # Beauvoir-Rivière
    (date(1973, 9, 1), "79", "49", _FORMER_COMMUNES, ("79224",)),
    (date(1973, 9, 1), "02", "59", _FORMER_COMMUNES, ("02285",)),
    (date(1971, 4, 1), "38", "69", _COMMUNES, ("69299",)),
    (date(1971, 1, 1), "80", "62", _COMMUNES, ("62909",)),
    (date(1969, 11, 29), "91", "78", _COMMUNES, ("78143", "78620")),
    (date(1967, 12, 31), "38", "69", _COMMUNES, _FROM_ISERE),
    (date(1967, 12, 31), "01", "69", _COMMUNES, _FROM_AIN),
    # From Italy.
    (date(1947, 9, 17), None, "06", _COMMUNES, ("06162", "06163")),
)
_PARIS_REFORM = date(1968, 1, 1)
_CORSICA_SPLIT = date(1976, 1, 1)
#: First day of the departments created since 1943. They keep their code, except 75, 78 and 91 to
#: 94, that other departments had before.
_CREATED = {
    **dict.fromkeys(("75", "78", "91", "92", "93", "94", "95"), _PARIS_REFORM),
    **dict.fromkeys(("2A", "2B"), _CORSICA_SPLIT),
    **dict.fromkeys(("971", "972", "973", "974"), date(1946, 3, 21)),
    "976": date(2011, 3, 31),
}
#: Former names: (last day excluded, name).
_FORMER_NAMES = {
    "04": (date(1970, 4, 13), "Basses-Alpes"),
    "22": (date(1990, 3, 8), "Côtes-du-Nord"),
    "44": (date(1957, 3, 9), "Loire-Inférieure"),
    "64": (date(1969, 10, 10), "Basses-Pyrénées"),
    "76": (date(1955, 1, 18), "Seine-Inférieure"),
}
_REGIONS_SINCE = date(1982, 3, 2)
_REGIONS_MERGED = date(2016, 1, 1)
_RENAMED = date(2016, 9, 29)
#: Those of France: (code, first day, day after the last one, departments, names since a day).
REGIONS = tuple(
    (code, start, end, tuple(departements.split()), names)
    for code, start, end, departements, names in (
        ("01", _REGIONS_SINCE, None, "971", "Guadeloupe"),
        ("02", _REGIONS_SINCE, None, "972", "Martinique"),
        ("03", _REGIONS_SINCE, None, "973", "Guyane"),
        ("04", _REGIONS_SINCE, None, "974", "La Réunion"),
        ("06", date(2011, 3, 31), None, "976", "Mayotte"),
        ("11", _REGIONS_SINCE, None, "75 77 78 91 92 93 94 95", "Île-de-France"),
        (
            "24",
            _REGIONS_SINCE,
            None,
            "18 28 36 37 41 45",
            {_REGIONS_SINCE: "Centre", date(2015, 1, 17): "Centre-Val de Loire"},
        ),
        ("52", _REGIONS_SINCE, None, "44 49 53 72 85", "Pays de la Loire"),
        ("53", _REGIONS_SINCE, None, "22 29 35 56", "Bretagne"),
        ("93", _REGIONS_SINCE, None, "04 05 06 13 83 84", "Provence-Alpes-Côte d'Azur"),
        ("94", _REGIONS_SINCE, None, "2A 2B", "Corse"),
        ("21", _REGIONS_SINCE, _REGIONS_MERGED, "08 10 51 52", "Champagne-Ardenne"),
        ("22", _REGIONS_SINCE, _REGIONS_MERGED, "02 60 80", "Picardie"),
        ("23", _REGIONS_SINCE, _REGIONS_MERGED, "27 76", "Haute-Normandie"),
        ("25", _REGIONS_SINCE, _REGIONS_MERGED, "14 50 61", "Basse-Normandie"),
        ("26", _REGIONS_SINCE, _REGIONS_MERGED, "21 58 71 89", "Bourgogne"),
        ("31", _REGIONS_SINCE, _REGIONS_MERGED, "59 62", "Nord-Pas-de-Calais"),
        ("41", _REGIONS_SINCE, _REGIONS_MERGED, "54 55 57 88", "Lorraine"),
        ("42", _REGIONS_SINCE, _REGIONS_MERGED, "67 68", "Alsace"),
        ("43", _REGIONS_SINCE, _REGIONS_MERGED, "25 39 70 90", "Franche-Comté"),
        ("54", _REGIONS_SINCE, _REGIONS_MERGED, "16 17 79 86", "Poitou-Charentes"),
        ("72", _REGIONS_SINCE, _REGIONS_MERGED, "24 33 40 47 64", "Aquitaine"),
        ("73", _REGIONS_SINCE, _REGIONS_MERGED, "09 12 31 32 46 65 81 82", "Midi-Pyrénées"),
        ("74", _REGIONS_SINCE, _REGIONS_MERGED, "19 23 87", "Limousin"),
        ("82", _REGIONS_SINCE, _REGIONS_MERGED, "01 07 26 38 42 69 73 74", "Rhône-Alpes"),
        ("83", _REGIONS_SINCE, _REGIONS_MERGED, "03 15 43 63", "Auvergne"),
        ("91", _REGIONS_SINCE, _REGIONS_MERGED, "11 30 34 48 66", "Languedoc-Roussillon"),
        ("27", _REGIONS_MERGED, None, "21 25 39 58 70 71 89 90", "Bourgogne-Franche-Comté"),
        ("28", _REGIONS_MERGED, None, "14 27 50 61 76", "Normandie"),
        (
            "32",
            _REGIONS_MERGED,
            None,
            "02 59 60 62 80",
            {_REGIONS_MERGED: "Nord-Pas-de-Calais-Picardie", _RENAMED: "Hauts-de-France"},
        ),
        (
            "44",
            _REGIONS_MERGED,
            None,
            "08 10 51 52 54 55 57 67 68 88",
            {_REGIONS_MERGED: "Alsace-Champagne-Ardenne-Lorraine", _RENAMED: "Grand Est"},
        ),
        (
            "75",
            _REGIONS_MERGED,
            None,
            "16 17 19 23 24 33 40 47 64 79 86 87",
            {
                _REGIONS_MERGED: "Aquitaine-Limousin-Poitou-Charentes",
                _RENAMED: "Nouvelle-Aquitaine",
            },
        ),
        (
            "76",
            _REGIONS_MERGED,
            None,
            "09 11 12 30 31 32 34 46 48 65 66 81 82",
            {_REGIONS_MERGED: "Languedoc-Roussillon-Midi-Pyrénées", _RENAMED: "Occitanie"},
        ),
        (
            "84",
            _REGIONS_MERGED,
            None,
            "01 03 07 15 26 38 42 43 63 69 73 74",
            "Auvergne-Rhône-Alpes",
        ),
    )
)


def department_of(commune):
    """The department of the code of a municipality, or of a postal code. None if there is none."""
    known = {department for _, _, _, departments, _ in REGIONS for department in departments}
    # A postal code starting with 20 does not say which part of Corsica it is.
    found = commune[: 3 if commune.startswith("97") else 2]
    return found if found in known else None


def region_of(department, year):
    """The region in the middle of a year."""
    day = date(year, 7, 1)
    for code, start, end, departments, _ in REGIONS:
        if department in departments and start <= day and (end is None or day < end):
            return code
    raise ValueError(f"No region for {department} in {year}.")


#: Local authorities that are neither a region nor a department: code, first day and region. The
#: departments that they cover still exist for the State.
_OTHER_AUTHORITIES = (
    ("69M", date(2015, 1, 1), ("82", "84")),  # Métropole de Lyon
    ("6AE", date(2021, 1, 1), ("44",)),  # Collectivité européenne d'Alsace
)
#: Those that are made of whole departments.
_MADE_OF = {"6AE": ("67", "68")}


class IgnDivisionsProvider(DataProvider):
    """The departments since 1943 and the regions since 1982, overseas included."""

    name = "ign_divisions"
    display_name = "IGN, ADMIN EXPRESS et Parcellaire Express ; Insee, Code officiel géographique"
    site_url = IgnProvider.site_url
    documentation_url = IgnProvider.documentation_url
    publisher = f"{IgnProvider.publisher} ; Insee"
    license = IgnProvider.license
    license_url = IgnProvider.license_url
    dataset_version = "COG CARTO PE 2026"
    dataset_url = IgnProvider.dataset_url
    citation = (
        "IGN, ADMIN EXPRESS COG CARTO PE 2026 et Parcellaire Express ; Insee, Code officiel "
        "géographique ; Licence Ouverte 2.0 (former limits rebuilt from the municipalities)"
    )

    def fetch(self, dataset, path):
        wanted = defaultdict(set, {_COMMUNES: set(_SEINE_COMMUNES)})
        for _, _, _, layer, codes in _TRANSFERS:
            wanted[layer] |= set(codes)
        with tempfile.TemporaryDirectory() as folder:
            answer = Path(folder) / "answer"
            content = {_DEPARTEMENTS: features(dataset.url, _DEPARTEMENTS, answer)}
            authorities = ", ".join(f"'{code}'" for code, _, _ in _OTHER_AUTHORITIES)
            only = f"code_insee IN ({authorities})"
            content[_AUTHORITIES] = features(dataset.url, _AUTHORITIES, answer, only)
            for layer, codes in sorted(wanted.items()):
                communes = ", ".join(f"'{code[:5]}'" for code in sorted(codes))
                only = f"code_insee IN ({communes})"
                content[layer] = features(dataset.url, layer, answer, only)
        encoded = json.dumps(content, ensure_ascii=False).encode()
        path.write_bytes(encoded)
        return hashlib.sha256(encoded).hexdigest()

    def read(self, path):
        content = json.loads(path.read_bytes())
        today = {
            feature["properties"]["code_insee"]: feature for feature in content.pop(_DEPARTEMENTS)
        }
        names = {code: feature["properties"]["nom_officiel"] for code, feature in today.items()}
        authorities = {
            feature["properties"]["code_insee"]: feature for feature in content.pop(_AUTHORITIES)
        }
        pieces = defaultdict(list)
        for layer, found in content.items():
            for feature in found:
                shape = _shape(feature)
                if layer == _REGISTRY:  # It draws every rock of the coast.
                    shape = shape.simplify(_NEAR, preserve_topology=True)
                pieces[layer, _code(layer, feature["properties"])].append(shape)
        history = _history({code: _shape(feature) for code, feature in today.items()}, pieces)
        for key, versions in sorted(history.items()):
            yield from _departement(key, versions, names)
        for code, start, end, departements, named in REGIONS:
            yield from _region(code, start, end, [history[key] for key in departements], named)
        for code, since, regions in _OTHER_AUTHORITIES:
            yield from _authority(code, since, regions, authorities[code])


def _code(layer, properties):
    code = properties["code_insee"]
    return f"{code}/{properties['com_abs']}" if layer == _SHEETS else code


def _shape(feature):
    shape = GEOSGeometry(json.dumps(feature["geometry"]), srid=4326)
    return shape if shape.valid else shape.buffer(0)


def _history(limits, pieces):
    """For each department, its (first day, day after the last one or None, outline)."""
    rewind = Rewind(limits)
    events = [(day, _give_back, transfer) for day, *transfer in _TRANSFERS]
    events += [(_CORSICA_SPLIT, _join_corsica, ()), (_PARIS_REFORM, _join_paris, ())]
    events += [
        (day, _undo_creation, (key,))
        for key, day in _CREATED.items()
        if day not in (_CORSICA_SPLIT, _PARIS_REFORM)
    ]
    for day, undo, arguments in sorted(events, key=lambda event: event[0], reverse=True):
        for key, outline in list(undo(rewind.now, pieces, *arguments)):
            rewind.before(day, key, outline)
    return rewind.stop(SINCE)


def _give_back(limits, pieces, former, new, layer, codes):
    land = unite(shape for code in codes for shape in pieces[layer, code])
    if land.empty:
        raise ValueError(f"No outline for {', '.join(codes)} in {layer}.")
    if new:
        left, land = take_away(limits[new], land, _CRUMB, _NEAR)
        yield new, left
    if former:
        yield former, unite([limits[former], land])


def _join_corsica(limits, pieces):
    yield "20", unite([limits["2A"], limits["2B"]])
    yield "2A", None
    yield "2B", None


def _join_paris(limits, pieces):
    new = [key for key, day in _CREATED.items() if day == _PARIS_REFORM]
    seine = unite(
        [limits["75"], *(shape for c in _SEINE_COMMUNES for shape in pieces[_COMMUNES, c])]
    )
    around = unite(limits[key] for key in new).difference(seine)
    yield "75-seine", seine
    yield "78-seine-et-oise", around
    for key in new:
        yield key, None


def _undo_creation(limits, pieces, key):
    yield key, None


def _departement(key, versions, names):
    code = key.partition("-")[0]
    name = {"20": "Corse", "75-seine": "Seine", "78-seine-et-oise": "Seine-et-Oise"}.get(
        key, names.get(key)
    )
    until, former_name = _FORMER_NAMES.get(key, (SINCE, ""))
    said = [Statement(start=until, names={"fr": name})]
    if former_name:
        said.append(Statement(start=SINCE, end=until, names={"fr": former_name}))
    said.append(Statement(start=SINCE, codes={"insee-departement": code}))
    regions = [region for region in REGIONS if key in region[3]]
    for region, start, end, _, _ in regions:
        said.append(Statement(start=start, end=end, part_of=(f"fr/region/{region}",)))
    for authority, since, _ in _OTHER_AUTHORITIES:
        if key in _MADE_OF.get(authority, ()):
            said.append(Statement(start=since, part_of=(f"fr/authority/{authority}",)))
    said.append(
        Statement(
            start=SINCE,
            end=min((start for _, start, _, _, _ in regions), default=None),
            part_of=(_FRANCE,),
        )
    )
    yield from division_records(
        f"fr/departement/{key}",
        label=name,
        level=2,
        type="departement",
        outlines=sorted(versions, key=lambda version: version[0]),
        statements=said,
    )


def _region(code, since, until, departements, names):
    names = names if isinstance(names, dict) else {since: names}
    changes = {start for versions in departements for start, _, _ in versions if start > since}
    starts = [since, *sorted(day for day in changes if not until or day < until)]
    outlines = [
        (
            start,
            end,
            unite(
                outline
                for versions in departements
                for first, following, outline in versions
                if first <= start and (not following or following > start)
            ),
        )
        for start, end in zip(starts, [*starts[1:], until], strict=True)
    ]
    ends = [*list(names)[1:], None]
    yield from division_records(
        f"fr/region/{code}",
        label=list(names.values())[-1],
        level=1,
        type="region",
        outlines=outlines,
        statements=[
            Statement(start=since, codes={"insee-region": code}, part_of=(_FRANCE,)),
            *(
                Statement(start=start, end=end, names={"fr": name})
                for (start, name), end in zip(names.items(), ends, strict=True)
            ),
        ],
    )


def _authority(code, since, regions, feature):
    name = feature["properties"]["nom_officiel"]
    spans = {region: (start, end) for region, start, end, _, _ in REGIONS}
    yield from division_records(
        f"fr/authority/{code}",
        label=name,
        level=2,
        type="authority",
        perspective=AUTHORITIES,
        outlines=[(since, None, _shape(feature))],
        statements=[
            Statement(start=since, names={"fr": name}, codes={"insee-collectivite": code}),
            *(
                Statement(
                    start=max(since, spans[region][0]),
                    end=spans[region][1],
                    part_of=(f"fr/region/{region}",),
                )
                for region in regions
            ),
        ],
    )
