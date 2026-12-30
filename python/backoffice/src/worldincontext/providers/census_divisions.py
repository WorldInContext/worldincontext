"""The states and counties of the United States since 1990, published by its Census Bureau."""

from datetime import date

from data_bridge import DataProvider
from django.contrib.gis.geos import GeometryCollection

from worldincontext.geography.borders.divisions import Statement, division_records
from worldincontext.geography.borders.records import KnownTerritory

from .census_borders import SINCE
from .files import download_all
from .layers import surface, zipped_layer

_ROOT = "https://www2.census.gov/geo/tiger/"
#: The territories already have an ISO code. Their first edition is the one of 2000.
TERRITORIES = {"60": "ASM", "66": "GUM", "69": "MNP", "72": "PRI", "78": "VIR"}
_TERRITORIES_SINCE = date(2000, 1, 1)
_STATES = ("cb_2025_us_state_5m", "GENZ2025/shp/cb_2025_us_state_5m.zip")
#: Day that each edition describes, file, address, and columns of the state and of the county.
_EDITIONS = (
    (SINCE, "co99_d90", "PREVGENZ/co/co90shp/co99_d90_shp.zip", ("ST", "CO")),
    (date(2000, 1, 1), "co99_d00", "PREVGENZ/co/co00shp/co99_d00_shp.zip", ("STATE", "COUNTY")),
    (
        date(2010, 1, 1),
        "gz_2010_us_050_00_20m",
        "GENZ2010/gz_2010_us_050_00_20m.zip",
        ("STATE", "COUNTY"),
    ),
    (
        date(2021, 1, 1),
        "cb_2021_us_county_20m",
        "GENZ2021/shp/cb_2021_us_county_20m.zip",
        ("STATEFP", "COUNTYFP"),
    ),
    (
        date(2025, 1, 1),
        "cb_2025_us_county_20m",
        "GENZ2025/shp/cb_2025_us_county_20m.zip",
        ("STATEFP", "COUNTYFP"),
    ),
)
_CONNECTICUT = {
    "09001": "Fairfield County",
    "09003": "Hartford County",
    "09005": "Litchfield County",
    "09007": "Middlesex County",
    "09009": "New Haven County",
    "09011": "New London County",
    "09013": "Tolland County",
    "09015": "Windham County",
}
_PLANNING_REGIONS = tuple(f"09{number}" for number in range(110, 191, 10))
#: The counties that changed, appeared or disappeared: (day, those before, those after). From
#: https://www.census.gov/programs-surveys/geography/technical-documentation/county-changes.html,
#: without the annexations by cities of Virginia, which are too small to be seen here. For
#: Connecticut, the day is the one of the final notice, 87 FR 34235.
_CHANGES = (
    (date(1990, 12, 7), ("02240", "02290"), ("02068", "02240", "02290")),
    (date(1992, 9, 22), ("02231",), ("02232", "02282")),
    (date(1995, 6, 30), ("51083", "51780"), ("51083",)),
    (date(1997, 7, 1), ("24031", "24033"), ("24031", "24033")),
    (date(1997, 11, 7), ("30031", "30067", "30113"), ("30031", "30067")),
    (date(2001, 7, 1), ("51005", "51560"), ("51005",)),
    (
        date(2001, 11, 15),
        ("08001", "08013", "08059", "08123"),
        ("08001", "08013", "08014", "08059", "08123"),
    ),
    (date(2007, 6, 20), ("02232",), ("02105", "02230")),
    (date(2008, 5, 19), ("02130", "02201"), ("02130", "02198")),
    (date(2008, 6, 1), ("02280",), ("02195", "02275")),
    (date(2013, 1, 3), ("02105", "02195", "02198"), ("02105", "02195", "02198")),
    (date(2013, 7, 1), ("51019", "51515"), ("51019",)),
    (date(2019, 1, 2), ("02261",), ("02063", "02066")),
    (date(2022, 6, 6), tuple(_CONNECTICUT), _PLANNING_REGIONS),
)
#: The same land under another name and code: (day, former code, code of today).
_RENAMED = (
    (date(1997, 7, 22), "12025", "12086"),
    (date(2015, 5, 1), "46113", "46102"),
    (date(2015, 7, 1), "02270", "02158"),
)
#: Names that are no longer in the latest edition.
_FORMER_NAMES = {
    "02201": "Prince of Wales-Outer Ketchikan Census Area",
    "02231": "Skagway-Yakutat-Angoon Census Area",
    "02232": "Skagway-Hoonah-Angoon Census Area",
    "02261": "Valdez-Cordova Census Area",
    "02270": "Wade Hampton Census Area",
    "02280": "Wrangell-Petersburg Census Area",
    "12025": "Dade County",
    "30113": "Yellowstone National Park",
    "46113": "Shannon County",
    "51515": "Bedford city",
    "51560": "Clifton Forge city",
    "51780": "South Boston city",
    **_CONNECTICUT,
}


class CensusDivisionsProvider(DataProvider):
    """The states, territories, counties and their equivalents, simplified for small scales.

    The editions redraw the coasts and limits: using each of them for its own period would show
    changes that never happened. The changes come from the list of the Census Bureau, and each
    county keeps the latest outline published between two of its changes.
    """

    name = "census_divisions"
    display_name = "U.S. Census Bureau, Cartographic Boundary Files"
    site_url = "https://www.census.gov/"
    documentation_url = (
        "https://www.census.gov/geographies/mapping-files/time-series/geo/"
        "cartographic-boundary.2025.html"
    )
    publisher = "U.S. Census Bureau"
    # See ``CensusBordersProvider``.
    license = "Free to use with acknowledgement"
    license_url = documentation_url
    dataset_version = "1990-2025, 1:5,000,000 and 1:20,000,000"
    dataset_url = _ROOT
    citation = (
        "U.S. Census Bureau, Cartographic Boundary Files 1990-2025, and Substantial Changes to "
        "Counties and County Equivalent Entities"
    )

    def fetch(self, dataset, path):
        files = {_STATES[0]: _STATES[1], **{name: url for _, name, url, _ in _EDITIONS}}
        return download_all({f"{n}.zip": f"{dataset.url}{url}" for n, url in files.items()}, path)

    def read(self, path):
        with _edition(path, _STATES[0]) as layer:
            states = {f.get("STATEFP"): (f.get("NAME"), _outline([f])) for f in layer}
        for fips, (name, outline) in sorted(states.items()):
            yield from _state(fips, name, outline)
        yield from _counties(path)


def _state(fips, name, outline):
    said = {"codes": {"us-fips": fips}, "part_of": (KnownTerritory(country="USA"),)}
    known = KnownTerritory(country=TERRITORIES[fips]) if fips in TERRITORIES else None
    yield from division_records(
        known or f"us/{fips}",
        label=name,
        level=1,
        type="us-territory" if known else "us-state",
        outlines=[(SINCE, None, outline)],
        # The territories already have names.
        statements=[Statement(start=SINCE, names={} if known else {"en": name}, **said)],
    )


def _counties(path):
    editions = []
    for day, name, _, columns in _EDITIONS:
        with _edition(path, name) as layer:
            features = {}
            for feature in layer:
                code = "".join(feature.get(column) or "" for column in columns)
                # The lakes have no county.
                if len(code) == 5:
                    features.setdefault(code, []).append(feature)
            # Reading all the outlines of the old editions would be long: few of them are used.
            wanted = features if day == _EDITIONS[-1][0] else features.keys() & _changed()
            editions.append((day, {code: _outline(features[code]) for code in sorted(wanted)}))
            if day == _EDITIONS[-1][0]:
                names = {code: found[0].get("NAMELSAD") for code, found in features.items()}
    names |= _FORMER_NAMES
    former = {code: (day, old) for day, old, code in _RENAMED}
    renamed = {old for _, old, _ in _RENAMED}
    for code in sorted({code for _, outlines in editions for code in outlines} - renamed):
        since = _TERRITORIES_SINCE if code[:2] in TERRITORIES else SINCE
        part_of = (
            KnownTerritory(country=TERRITORIES[code[:2]])
            if code[:2] in TERRITORIES
            else f"us/{code[:2]}"
        )
        day, old = former.get(code, (since, None))
        said = [
            Statement(
                start=day, names={"en": names[code]}, codes={"us-fips": code}, part_of=(part_of,)
            )
        ]
        if old:
            said.append(
                Statement(
                    start=since,
                    end=day,
                    names={"en": names[old]},
                    codes={"us-fips": old},
                    part_of=(part_of,),
                )
            )
        if code == "02195":
            # A census area until it became a borough, with another land.
            borough = date(2013, 1, 3)
            said = [
                Statement(start=borough, names={"en": names[code]}),
                Statement(
                    start=since,
                    end=borough,
                    names={"en": "Petersburg Census Area"},
                ),
                Statement(start=since, codes={"us-fips": code}, part_of=(part_of,)),
            ]
        yield from division_records(
            f"us/{code}",
            label=names[code],
            level=2,
            type="us-county",
            outlines=[
                (start, end, _latest(code, start, end, editions))
                for start, end in _periods(code, since)
            ],
            statements=said,
        )


def _changed():
    return {code for _, before, after in _CHANGES for code in (*before, *after)}


def _periods(code, since):
    """(start, end) of each outline of a county."""
    start = since
    if any(code in after and code not in before for _, before, after in _CHANGES):
        start = None
    for day, before, after in _CHANGES:
        if code in before and start:
            yield start, day
            start = None
        if code in after:
            start = day
    if start:
        yield start, None


def _latest(code, start, end, editions):
    for day, outlines in reversed(editions):
        if day >= start and (end is None or day < end) and code in outlines:
            return outlines[code]
    raise ValueError(f"No edition shows the county {code} from {start} to {end}.")


def _edition(path, name):
    return zipped_layer(path, f"{name}.shp", archived_in=f"{name}.zip")


def _outline(features):
    # The old editions have one feature for each island, and sometimes do not say their datum: the
    # difference between NAD 27, NAD 83 and WGS 84 cannot be seen at these scales.
    parts = [surface(feature) for feature in features]
    united = GeometryCollection(*(part if part.valid else part.buffer(0) for part in parts))
    outline = united.unary_union
    outline.srid = 4326
    return outline
