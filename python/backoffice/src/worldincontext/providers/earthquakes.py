"""Earthquakes since the year 1: those that mattered to people, then all the strong ones."""

import csv
import io
import json
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

from data_bridge import DataProvider, Fact, Rejection
from django_events.loading import EventFact

from . import hazel
from .files import download_all
from .partial_dates import moment, partial_date

EARTHQUAKE = "earthquake"
#: Register of the points under which the ground broke: the code is `latitude,longitude`.
EPICENTRE = "epicentre"
#: Below, an earthquake that did no harm is too common to be listed: 150 a year from 6.
_STRONG = 6.5
_CATALOGUE = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&eventtype=earthquake"
    f"&starttime=1900-01-01&orderby=time-asc&minmagnitude={_STRONG}"
)
_COUNTRIES = Path(__file__).with_name("earthquake_countries.csv")
#: How far apart the two lists can put the same earthquake. For those of a century ago, they often
#: disagree on the place. The aftershocks, in the same place, come later.
_SAME_TIME, _SAME_PLACE_KM = timedelta(minutes=10), 1000


class EarthquakesProvider(DataProvider):
    """The significant earthquakes of the NOAA, completed with the catalogue of the USGS."""

    name = "earthquakes"
    display_name = "Significant Earthquake Database and ANSS Comprehensive Catalog"
    site_url = "https://www.ngdc.noaa.gov/hazel/view/hazards/earthquake/search"
    documentation_url = "https://earthquake.usgs.gov/fdsnws/event/1/"
    publisher = "NOAA et USGS"
    license = "CC0 1.0 (NOAA), domaine public (USGS)"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "live"
    dataset_url = _CATALOGUE
    citation = (
        "NCEI/WDS Global Significant Earthquake Database, NOAA, doi:10.7289/V5TD9V7K ; "
        "ANSS Comprehensive Earthquake Catalog, U.S. Geological Survey, doi:10.5066/F7MS3QZH"
    )

    def fetch(self, dataset, path):
        significant = hazel.download_events("earthquakes")
        return download_all(
            {"usgs.csv": dataset.url}, path, compress=True, texts={"noaa.json": significant}
        )

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            significant = json.loads(archive.read("noaa.json"))
            strong = csv.DictReader(io.StringIO(archive.read("usgs.csv").decode("utf-8")))
        with _COUNTRIES.open(encoding="utf-8", newline="") as file:
            countries = {row["english"]: row["french"] for row in csv.DictReader(file)}
        known = defaultdict(list)
        for event in significant:
            key = f"noaa/{event['id']}"
            try:
                yield Fact(key, _significant(key, event, countries))
            except ValueError as error:
                yield Rejection(key, f"{event['locationName']}, {event['year']}: {error}")
                continue
            if event.get("day") and event.get("latitude") is not None:
                known[partial_date(event["year"], event["month"], event["day"]).earliest].append(
                    event
                )
        for row in strong:
            time = datetime.fromisoformat(row["time"]).replace(tzinfo=None)
            around = (time.date() + timedelta(days=days) for days in (-1, 0, 1))
            if not any(_is_same(row, time, event) for day in around for event in known[day]):
                yield Fact(f"usgs/{row['id']}", _strong(row, time, countries))


def _significant(key, event, countries):
    country = countries.get(event["country"])
    if country is None:
        raise ValueError(f"{event['country']} is not in {_COUNTRIES.name}.")
    magnitude, point = event.get("eqMagnitude"), event.get("latitude")
    return EventFact(
        category=EARTHQUAKE,
        code=key,
        title=_title(country, magnitude),
        valid=moment(partial_date(event["year"], event.get("month"), event.get("day"))),
        location=" ".join(event["locationName"].split()),
        places=() if point is None else ((EPICENTRE, _code_of(point, event["longitude"])),),
        deaths=hazel.deaths_of(event),
        citation="NOAA, https://www.ngdc.noaa.gov/hazel/view/hazards/earthquake/"
        f"event-more-info/{event['id']}",
        note=" ".join(
            filter(
                None,
                [
                    f"Profondeur : {event['eqDepth']} km." if event.get("eqDepth") else "",
                    "Il a provoqué un tsunami." if event.get("tsunamiEventId") else "",
                    hazel.about_deaths(event),
                ],
            )
        ),
    )


def _strong(row, time, countries):
    # `45 km SSE of Kokopo, Papua New Guinea`, but also `Fiji region`.
    area = row["place"].rpartition(",")[2].strip().removesuffix(" region").upper()
    return EventFact(
        category=EARTHQUAKE,
        code=f"usgs/{row['id']}",
        title=_title(countries.get(area), float(row["mag"])),
        valid=moment(partial_date(time.year, time.month, time.day)),
        location=row["place"],
        places=((EPICENTRE, _code_of(row["latitude"], row["longitude"])),),
        citation=f"USGS, https://earthquake.usgs.gov/earthquakes/eventpage/{row['id']}",
        note=f"Profondeur : {float(row['depth']):.0f} km." if row["depth"] else "",
    )


def _title(country, magnitude):
    strength = magnitude and f"magnitude {magnitude:.1f}".replace(".", ",")
    title = ", ".join(filter(None, [country, strength]))
    return title[:1].upper() + title[1:]


def _code_of(latitude, longitude):
    return f"{float(latitude):.3f},{float(longitude):.3f}"


def _is_same(row, time, event):
    if "hour" in event and "minute" in event:
        start = datetime(
            *(event[name] for name in ("year", "month", "day", "hour", "minute")),
        )
        if abs(time - start) > _SAME_TIME:
            return False
    here = (float(row["latitude"]), float(row["longitude"]))
    return _distance(*here, event["latitude"], event["longitude"]) <= _SAME_PLACE_KM


def _distance(latitude, longitude, other_latitude, other_longitude):
    """Kilometres between two points."""
    north, south = radians(latitude), radians(other_latitude)
    half = sin((north - south) / 2) ** 2 + (
        cos(north) * cos(south) * sin(radians(longitude - other_longitude) / 2) ** 2
    )
    return 2 * 6371 * asin(min(1, sqrt(half)))


def point_of(code):
    """The latitude and the longitude of an epicentre."""
    latitude, longitude = code.split(",")
    return Decimal(latitude), Decimal(longitude)
