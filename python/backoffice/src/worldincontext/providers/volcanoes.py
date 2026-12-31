"""Eruptions since the year 1, their volcanoes, and the deaths that they caused."""

import json
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from data_bridge import DataProvider, Fact, Rejection, download
from django_events.loading import EventFact
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.places import PlaceFact
from django_temporal_core.values import Precision

from . import hazel
from .files import download_all
from .partial_dates import day_after, moment, partial_date

ERUPTION, ACCIDENT = "eruption", "volcanic-accident"
#: Register of the volcanoes.
VOLCANO = "gvp-volcano"
_LAYER = (
    "https://webservices.volcano.si.edu/geoserver/GVP-VOTW/ows?service=WFS&version=1.0.0"
    "&request=GetFeature&outputFormat=application/json&typeName=GVP-VOTW:"
)
_ERUPTIONS = f"{_LAYER}Smithsonian_VOTW_Holocene_Eruptions"
#: The same ones since 1960, with those that go on.
_RECENT = f"{_LAYER}E3WebApp_Eruptions1960"
#: An eruption dated less precisely, in years, would be shown for decades without being there.
_VAGUE = 10


class _SmithsonianProvider(DataProvider):
    abstract = True
    site_url = "https://volcano.si.edu/"
    documentation_url = "https://volcano.si.edu/database/webservices.cfm"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"


class EruptionsProvider(_SmithsonianProvider):
    """The eruptions of the Smithsonian Institution, with the deaths counted by the NOAA."""

    name = "eruptions"
    display_name = "Volcanoes of the World, eruptions"
    publisher = "Smithsonian Institution et NOAA"
    dataset_url = _ERUPTIONS
    citation = (
        "Volcanoes of the World, compiled by Venzke, E., Global Volcanism Program, Smithsonian "
        "Institution ; NCEI/WDS Global Significant Volcanic Eruptions "
        "Database, NOAA, doi:10.7289/V5JW8BSH"
    )

    def fetch(self, dataset, path):
        files = {"eruptions.json": dataset.url, "recent.json": _RECENT}
        harm = hazel.download_events("volcanoes")
        return download_all(files, path, compress=True, texts={"noaa.json": harm})

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            eruptions, recent, harm = (
                json.loads(archive.read(name))
                for name in ("eruptions.json", "recent.json", "noaa.json")
            )
        going_on = {
            row["Activity_ID"] for row in _rows(recent) if row["ContinuingEruption"] == "True"
        }
        periods, rows = defaultdict(dict), {}
        for row in _rows(eruptions):
            number = row["Eruption_Number"]
            if row["Activity_Type"] != "Confirmed Eruption":
                continue
            try:
                period = _period(row, number in going_on)
            except ValueError as error:
                yield Rejection(f"gvp/{number}", f"{row['Volcano_Name']}: {error}")
                continue
            periods[row["Volcano_Number"]][number], rows[number] = period, row
        harmful = defaultdict(list)
        for event in harm:
            if not hazel.deaths_of(event) and not hazel.about_deaths(event):
                continue
            key = f"noaa/{event['id']}"
            try:
                day = partial_date(event["year"], event.get("month"), event.get("day"))
            except ValueError as error:
                yield Rejection(key, f"{event['name']}: {error}")
                continue
            volcano = event.get("volcanoLocationNewNum")
            if number := _eruption_of(day, periods.get(volcano, {})):
                harmful[number].append((day, event))
            elif event.get("earthquakeEventId"):
                # The mountain shook without an eruption: the earthquake has its own fact.
                yield Rejection(key, f"{event['name']}, {event['year']}: this is an earthquake.")
            else:
                yield Fact(key, _accident(key, volcano, day, event))
        for number, row in rows.items():
            period = periods[row["Volcano_Number"]][number]
            yield Fact(f"gvp/{number}", _eruption(row, period, harmful[number]))


class VolcanoesProvider(_SmithsonianProvider):
    """The name and the point of each volcano that has a known eruption."""

    name = "volcanoes"
    display_name = "Volcanoes of the World, volcanoes"
    publisher = "Smithsonian Institution"
    dataset_url = f"{_ERUPTIONS}&propertyName=Volcano_Number,Volcano_Name,GeoLocation"
    citation = "Volcanoes of the World, Global Volcanism Program, Smithsonian Institution"

    def fetch(self, dataset, path):
        return download(dataset.url, path)

    def read(self, path):
        seen = set()
        for feature in json.loads(path.read_bytes())["features"]:
            row, geometry = feature["properties"], feature["geometry"]
            number = str(row["Volcano_Number"])
            if number in seen or not geometry:
                continue
            seen.add(number)
            longitude, latitude = geometry["coordinates"]
            yield Fact(
                number,
                PlaceFact(
                    scheme=VOLCANO,
                    code=number,
                    name=row["Volcano_Name"],
                    latitude=Decimal(str(latitude)),
                    longitude=Decimal(str(longitude)),
                    citation=self.citation,
                ),
            )


def _rows(layer):
    return [feature["properties"] for feature in layer["features"]]


def _eruption(row, period, harmful):
    strength = row["ExplosivityIndexMax"]
    # Several accidents of one eruption: the source does not say if they were counted together.
    [deaths] = [hazel.deaths_of(event) for _, event in harmful] if len(harmful) == 1 else [None]
    notes = [
        f"Indice d'explosivité volcanique : {strength} sur 8." if strength is not None else "",
        "La date du début est incertaine."
        if "?" in (row["StartDateYearModifier"], row["StartDateDayModifier"])
        else "",
        "La date de la fin n'est pas connue."
        if not row["EndDateYear"] and period.end.precision != Precision.UNKNOWN
        else "",
    ]
    if len(harmful) == 1:
        notes.append(hazel.about_deaths(harmful[0][1]))
    elif harmful:
        counts = (
            f"{hazel.deaths_of(event) or 'nombre inconnu'} ({day.earliest.year})"
            for day, event in harmful
        )
        notes.append(f"Morts en plusieurs fois, selon la NOAA : {', '.join(counts)}.")
    sources = [f"Smithsonian, https://volcano.si.edu/volcano.cfm?vn={row['Volcano_Number']}"]
    if harmful:
        sources.append("NOAA pour les morts, doi:10.7289/V5JW8BSH")
    return EventFact(
        category=ERUPTION,
        code=f"gvp/{row['Eruption_Number']}",
        title=row["Volcano_Name"],
        valid=period,
        location=row["ActivityArea"] or "",
        places=((VOLCANO, str(row["Volcano_Number"])),),
        deaths=deaths,
        citation=" ; ".join(sources),
        note=" ".join(filter(None, notes)),
    )


def _accident(key, volcano, day, event):
    return EventFact(
        category=ACCIDENT,
        code=key,
        title=event["name"],
        valid=moment(day),
        location=", ".join(dict.fromkeys([event["location"], event["country"]])),
        places=((VOLCANO, str(volcano)),) if volcano else (),
        deaths=hazel.deaths_of(event),
        citation="NOAA, doi:10.7289/V5JW8BSH",
        note=hazel.about_deaths(event),
    )


def _eruption_of(day, periods):
    """The number of the eruption of that day, or else of the only one that began that year.

    The two sources do not always agree on the day: Pompeii fell in August for one, and in October
    for the other.
    """
    possible = [
        (period.start.earliest, number)
        for number, period in periods.items()
        if period.start.earliest <= day.latest
        and (period.end.latest is None or day.earliest < period.end.latest)
    ]
    if possible:
        return max(possible)[1]
    same_year = [
        number
        for number, period in periods.items()
        if period.start.earliest.year <= day.latest.year
        and day.earliest.year <= period.start.latest.year
    ]
    return same_year[0] if len(same_year) == 1 else None


def _period(row, goes_on):
    start = _bound(row, "Start")
    if goes_on:
        return TemporalRange(start, PartialDate.unknown())
    if row["EndDateYear"]:
        return TemporalRange(start, day_after(start, _bound(row, "End")))
    # Most of them were short: they are not shown after the year of their start.
    rest = PartialDate.between(start.earliest, date(start.latest.year, 12, 31))
    return TemporalRange(start, day_after(start, rest))


def _bound(row, side):
    """The first or the last day of an eruption, as precisely as the source says."""
    year, month, day, years, days, modifier = (
        row[f"{side}Date{name}"]
        for name in (
            "Year",
            "Month",
            "Day",
            "YearUncertainty",
            "DayUncertainty",
            "DayModifier",
        )
    )
    known = partial_date(year, month, day)
    if years and years > _VAGUE:
        raise ValueError(f"the date is too imprecise, {years} years around {year}.")
    first, last = known.earliest, known.latest
    if years:
        first, last = date(max(1, year - years), 1, 1), date(year + years, 12, 31)
    elif days:
        margin = timedelta(days=days)
        first, last = first - margin, last + margin
    if modifier == "<":
        first = min(first, date(year, 1, 1))
    elif modifier == ">":
        last = max(last, date(year, 12, 31))
    if (first, last) == (known.earliest, known.latest):
        return known
    return PartialDate.between(first, last)
