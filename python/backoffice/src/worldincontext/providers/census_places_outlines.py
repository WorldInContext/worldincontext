"""The cities, towns and villages of the United States since 1990, by its Census Bureau."""

import re
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date

from data_bridge import DataProvider

from worldincontext.geography.borders.divisions import Statement, division_records
from worldincontext.geography.borders.records import KnownTerritory

from .census_divisions import TERRITORIES, CensusDivisionsProvider
from .files import download_all, download_text
from .layers import surface, zipped_layer
from .rewind import unite
from .simplify import simplify_together

#: The pipeline that records the states.
_STATES = "census-united-states-divisions"
#: First day that each edition describes, its folder, its files (one for each state, or one for
#: the whole country) and their encoding. A list of the changes in between does not exist.
_EDITIONS = {
    1990: ("PREVGENZ/pl/pl90shp/", r"pl\d\d_d90_shp\.zip", "utf-8"),
    2000: ("PREVGENZ/pl/pl00shp/", r"pl\d\d_d00_shp\.zip", "utf-8"),
    2010: ("GENZ2010/", r"gz_2010_\d\d_160_00_500k\.zip", "latin-1"),
    2020: ("GENZ2020/shp/", r"cb_2020_us_place_500k\.zip", "utf-8"),
    2025: ("GENZ2025/shp/", r"cb_2025_us_place_500k\.zip", "utf-8"),
}
_SHAPES = re.compile(r"\.shp$")
#: The territories have an ISO code. The United States administered Palau until 1994.
_TERRITORIES = TERRITORIES | {"70": "PLW"}
#: Columns of the state, of the place and of its name, in the order in which to look for them.
_COLUMNS = (
    ("STATEFP", "PLACEFP", "NAME"),
    ("STATE", "PLACEFP", "NAME"),
    ("STATE", "PLACE", "NAME"),
    ("ST", "PL_FIPS", "NAME"),
)
#: The oldest edition adds the kind of place to the name.
_KIND = re.compile(r" (city|town|village|borough|municipality|comunidad|zona urbana|CDP)$")
#: It also writes the accents after their letter: "Bren#as" for "Breñas".
_ACCENTS = str.maketrans(
    {
        "]": "\N{COMBINING ACUTE ACCENT}",
        "#": "\N{COMBINING TILDE}",
        "[": "\N{COMBINING DIAERESIS}",
    }
)
#: In degrees, about 50 m.
_TOLERANCE = 5e-4
#: The editions draw the same limits differently: below this share of the surface, nothing moved.
_SAME_LAND = 0.03


class CensusPlacesProvider(DataProvider):
    """The incorporated places, and those that the Census Bureau defines for its statistics.

    Cities often annex land, and nobody publishes the dates: each outline is shown from the day
    of the edition where it appears to the day of the next one.
    """

    name = "census_places_outlines"
    display_name = CensusDivisionsProvider.display_name
    site_url = CensusDivisionsProvider.site_url
    documentation_url = CensusDivisionsProvider.documentation_url
    publisher = CensusDivisionsProvider.publisher
    license = CensusDivisionsProvider.license
    license_url = CensusDivisionsProvider.license_url
    dataset_version = "1990-2025, 1:500,000"
    dataset_url = CensusDivisionsProvider.dataset_url
    citation = "U.S. Census Bureau, Cartographic Boundary Files 1990-2025, places (simplified)"

    def fetch(self, dataset, path):
        files = {}
        for year, (folder, pattern, _) in _EDITIONS.items():
            page = download_text(f"{dataset.url}{folder}")
            for name in sorted(set(re.findall(f'href="({pattern})"', page))):
                files[f"{year}/{name}"] = f"{dataset.url}{folder}{name}"
        return download_all(files, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
        history = defaultdict(list)
        for year in sorted(_EDITIONS):
            files = [name for name in names if name.startswith(f"{year}/")]
            for code, place in _read_edition(path, files, _EDITIONS[year][2]).items():
                history[code].append((year, *place))
        for code, editions in sorted(history.items()):
            yield from _place(code, editions)


def _read_edition(path, files, encoding):
    """The (name, outline) of the places, by code."""
    found = defaultdict(list)
    names = {}
    for file in files:
        with zipped_layer(path, _SHAPES, archived_in=file, encoding=encoding) as layer:
            state, place, name = next(c for c in _COLUMNS if set(c) <= set(layer.fields))
            for feature in layer:
                code = f"{feature.get(state) or ''}{feature.get(place) or ''}"
                # What is outside of any place has no code, or only nines.
                if len(code) != 7 or code.endswith("99999") or not feature.get(name):
                    continue
                names[code] = _plain(feature.get(name))
                shape = surface(feature)
                shape.srid = 4326
                found[code].append(shape)
    shapes = simplify_together([unite(parts) for parts in found.values()], _TOLERANCE)
    return {code: (names[code], shape) for code, shape in zip(found, shapes, strict=True)}


def _plain(name):
    return unicodedata.normalize("NFC", _KIND.sub("", name).translate(_ACCENTS))


def _place(code, editions):
    years = sorted(_EDITIONS)
    following = dict(zip(years, [*years[1:], None], strict=True))
    outlines, statements = [], []
    state = code[:2]
    parent = (
        KnownTerritory(country=_TERRITORIES[state])
        if state in _TERRITORIES
        else KnownTerritory(source=_STATES, key=f"us/{state}")
    )
    later = None
    for year, name, outline in reversed(editions):
        end = following[year]
        if later and later[0] == end and _is_same(later[1], outline):
            outline = later[1]
        later = (year, outline)
        start, end = date(year, 1, 1), date(end, 1, 1) if end else None
        outlines.append((start, end, outline))
        statements.append(
            Statement(
                start=start,
                end=end,
                names={"en": name},
                codes={"us-fips": code},
                part_of=(parent,),
            )
        )
    yield from division_records(
        f"us/place/{code}",
        label=editions[-1][1],
        level=3,
        type="us-place",
        outlines=outlines,
        statements=statements,
    )


def _is_same(one, other):
    return one.sym_difference(other).area < _SAME_LAND * one.area
