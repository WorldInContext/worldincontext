"""Fights located one by one since 1989, from the conflict data program of Uppsala University."""

import csv
import io
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import requests
from data_bridge import DataProvider, DownloadError, Fact, Rejection
from django_events.loading import EventFact
from django_temporal_core import PartialDate, TemporalRange

from .files import download_all

CONFLICT, FIGHTING = "conflict", "fighting"
#: Register of the cells: squares of half a degree, about 55 km wide at the equator.
CELLS = "prio-grid"
_PAGE = "https://ucdp.uu.se/downloads/"
_FINAL = re.compile(r"https://ucdp\.uu\.se/downloads/ged/ged(\d+)-csv\.zip")
_CANDIDATE = re.compile(
    r"https://ucdp\.uu\.se/downloads/candidateged/(GEDEvent_v[\d_]+)\.csv", re.I
)
_NAMES = Path(__file__).with_name("ucdp_names.csv")
#: Between a state and a group or another state, then between groups. The third type is violence
#: against people who do not fight: it is not a fight.
_STATE, _GROUPS = "1", "2"
#: The town, its surroundings or the district. Beyond, only the region or the country is known.
_LOCATED = {"1", "2", "3"}
#: Only known to be somewhere in a period of several months. A quarter of the deaths are there.
_LONG = "5"
#: Without a fight for longer, it is another episode of the conflict.
_PAUSE = 12
#: Deaths that make a conflict between groups one to list. All of them are in the zones.
_MANY = 1000


@dataclass
class _Conflict:
    name: str = ""
    kind: str = ""
    #: By period: its first and its last months, numbered since the year 0. Most fights are in one
    #: month. One counts even when its place is not known.
    deaths: Counter = field(default_factory=Counter)
    cells: dict = field(default_factory=lambda: defaultdict(set))
    countries: dict = field(default_factory=lambda: defaultdict(Counter))


class UcdpProvider(DataProvider):
    """The final edition, then the candidate events of the months since."""

    name = "ucdp"
    display_name = "UCDP Georeferenced Event Dataset"
    site_url = "https://ucdp.uu.se/"
    documentation_url = "https://ucdp.uu.se/downloads/"
    publisher = "Uppsala Conflict Data Program"
    license = "CC BY 4.0"
    license_url = "https://creativecommons.org/licenses/by/4.0/"
    dataset_version = "live"
    dataset_url = _PAGE
    citation = (
        "UCDP Georeferenced Event Dataset and Candidate Events Dataset, Uppsala University ; "
        "Sundberg & Melander, 2013 ; Davies, Pettersson & Öberg, 2026 ; Hegre et al., 2020"
    )

    def fetch(self, dataset, path):
        try:
            page = requests.get(_PAGE, timeout=60)
            page.raise_for_status()
        except requests.RequestException as error:
            raise DownloadError(f"{_PAGE}: {error}") from error
        finals = {int(match[1]): match[0] for match in _FINAL.finditer(page.text)}
        if not finals:
            raise DownloadError(f"{_PAGE}: no link to the dataset.")
        # The links to the candidate events are those of the months that the page still gives.
        links = {f"{match[1]}.csv": match[0] for match in _CANDIDATE.finditer(page.text)}
        files = {"final.zip": finals[max(finals)], **dict(sorted(links.items()))}
        return download_all(files, path, compress=True)

    def read(self, path):
        conflicts, left_out, last = _conflicts(path)
        names = _names()
        for key, conflict in conflicts.items():
            yield from _facts(key, conflict, names, last)
        for reason, count in left_out.items():
            yield Rejection(f"count/{reason}", f"{count} {reason}.")


def _rows(path):
    """The final events, then the candidate ones of the years after them."""
    csv.field_size_limit(1 << 27)  # Some events cite hundreds of articles.
    with zipfile.ZipFile(path) as archive:
        with (
            archive.open("final.zip") as inner,
            zipfile.ZipFile(io.BytesIO(inner.read())) as final,
        ):
            name = next(name for name in final.namelist() if name.endswith(".csv"))
            last = 0
            with final.open(name) as file:
                for row in csv.DictReader(io.TextIOWrapper(file, "utf-8-sig")):
                    last = max(last, int(row["year"]))
                    yield row
        seen = set()
        for name in archive.namelist():
            if name == "final.zip":
                continue
            with archive.open(name) as file:
                for row in csv.DictReader(io.TextIOWrapper(file, "utf-8-sig")):
                    # A file of several months can repeat those of the others.
                    if int(row["year"]) > last and row["id"] not in seen:
                        seen.add(row["id"])
                        yield row


def _conflicts(path):
    conflicts, left_out, last = defaultdict(_Conflict), Counter(), 0
    for row in _rows(path):
        if row["type_of_violence"] not in (_STATE, _GROUPS):
            continue
        first = end_of_fight = _month(row["date_start"])
        if row["date_prec"] == _LONG:
            end_of_fight = max(first, _month(row["date_end"]))
        last = max(last, first)
        if row["code_status"] != "Clear":
            left_out["fights left out, still being checked by the source"] += 1
            continue
        conflict, period = conflicts[row["conflict_new_id"]], (first, end_of_fight)
        conflict.name, conflict.kind = row["conflict_name"], row["type_of_violence"]
        conflict.countries[period][row["country"]] += 1
        conflict.deaths[period] += int(row["best"])
        if row["where_prec"] in _LOCATED:
            conflict.cells[period].add(row["priogrid_gid"])
        else:
            left_out["fights outside the zones: only their region or country is known"] += 1
    return conflicts, left_out, last


def _facts(key, conflict, names, last):
    title = _title(conflict, names)[:300]
    for periods in _episodes(sorted(conflict.deaths)):
        deaths = sum(conflict.deaths[period] for period in periods)
        start, end = periods[0][0], max(end for _, end in periods)
        episode = f"{key}/{_first_day(start):%Y-%m}"
        if conflict.kind == _STATE or deaths >= _MANY:
            goes_on = end > last - _PAUSE
            countries = sum((conflict.countries[period] for period in periods), Counter())
            yield Fact(
                episode,
                EventFact(
                    category=CONFLICT,
                    code=episode,
                    title=title,
                    valid=TemporalRange(
                        _first_day(start),
                        PartialDate.unknown() if goes_on else _first_day(end + 1),
                    ),
                    location=", ".join(
                        dict.fromkeys(
                            names["country"].get(name, name)
                            for name, _ in sorted(
                                countries.items(), key=lambda item: (-item[1], item[0])
                            )
                        )
                    ),
                    deaths=deaths or None,
                    citation=f"https://ucdp.uu.se/conflict/{key}",
                    note=f"Nom dans la source : {conflict.name}."
                    + (f" Morts comptés jusqu'en {_first_day(last):%m/%Y}." if goes_on else ""),
                ),
            )
        for first, end in periods:
            # Not named after the episode, whose first month can change in another edition.
            name = f"{key}/month/{_first_day(first):%Y-%m}"
            yield Fact(
                name if first == end else f"{name}/{_first_day(end):%Y-%m}",
                EventFact(
                    category=FIGHTING,
                    part_of=(episode,),
                    title=title,
                    valid=TemporalRange(_first_day(first), _first_day(end + 1)),
                    places=tuple(
                        (CELLS, cell)
                        for cell in sorted(conflict.cells.get((first, end), ()), key=int)
                    ),
                    # A fight without a known death is not a fight without deaths.
                    deaths=conflict.deaths[first, end] or None,
                ),
            )


def _episodes(periods):
    """Periods of fights, cut where there is none for longer than a year."""
    episodes, last = [], None
    for first, end in periods:
        if last is None or first - last > _PAUSE:
            episodes.append([])
        episodes[-1].append((first, end))
        last = max(last or end, end)
    return episodes


def _month(text):
    return int(text[:4]) * 12 + int(text[5:7]) - 1


def _first_day(month):
    return date(month // 12, month % 12 + 1, 1)


def _names():
    """The French names of the countries and of what the conflicts are about, by kind."""
    names = defaultdict(dict)
    with _NAMES.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            names[row["kind"]][row["english"]] = row["french"]
    return names


def _title(conflict, names):
    """`Syrie, pour le gouvernement`, `Russie – Ukraine`, or the names of the groups."""
    if conflict.kind == _GROUPS:
        return " ".join(conflict.name.split())
    sides, _, stake = conflict.name.partition(": ")
    title = " – ".join(
        ", ".join(names["country"].get(name, name) for name in side.split(", "))
        for side in sides.split(" - ")
    )
    if not stake:
        return title
    stakes = [stake] if stake in names["stake"] else stake.split("/")
    return f"{title}, pour {' et '.join(names['stake'].get(name, name) for name in stakes)}"


def middle_of(cell):
    """The latitude and the longitude of the middle of a cell, from its number."""
    row, column = divmod(int(cell) - 1, 720)
    return -89.75 + row / 2, -179.75 + column / 2
