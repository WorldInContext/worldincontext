import csv
import io
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from data_bridge import DataProvider, DownloadError, Rejection
from django_elections.loading import ChoiceFact

from worldincontext.politics.elections.records import ElectionRecord, ResultRecord

from .files import download_all, download_text
from .german_parties import code_of, party
from .german_places import LAENDER, REGISTER, country_on

SITE = "https://www.bundeswahlleiterin.de"

#: By code of the source: kind, name, folder of the site, and what a reader must know.
_KINDS = {
    "btw": (
        "parliament",
        "Élections fédérales allemandes de {year}",
        "bundestagswahlen",
        "La CDU et la CSU siègent ensemble, mais sont comptées à part : la CSU ne se présente "
        "qu'en Bavière, et la CDU partout ailleurs.",
    ),
    "ew": (
        "european",
        "Élections européennes de {year} en Allemagne",
        "europawahlen",
        "La CDU et la CSU sont comptées à part : la CSU ne se présente qu'en Bavière, et la CDU "
        "partout ailleurs.",
    ),
}
_SECOND_VOTES = (
    "Les voix sont les secondes voix, celles des listes de partis, qui décident du nombre de "
    "sièges."
)
_NOTES = {
    ("btw", 2021): "Avec le vote refait dans une partie de Berlin le 11 février 2024.",
}
_WITHOUT_BERLIN = "Berlin-Ouest ne votait pas : son parlement désignait ses députés."

#: The day of each election. The files with the results of the past do not say it.
_DAYS = {
    "btw": [
        date(1949, 8, 14), date(1953, 9, 6), date(1957, 9, 15), date(1961, 9, 17),
        date(1965, 9, 19), date(1969, 9, 28), date(1972, 11, 19), date(1976, 10, 3),
        date(1980, 10, 5), date(1983, 3, 6), date(1987, 1, 25), date(1990, 12, 2),
        date(1994, 10, 16), date(1998, 9, 27), date(2002, 9, 22), date(2005, 9, 18),
        date(2009, 9, 27), date(2013, 9, 22), date(2017, 9, 24), date(2021, 9, 26),
        date(2025, 2, 23),
    ],
    "ew": [
        date(1979, 6, 10), date(1984, 6, 17), date(1989, 6, 18), date(1994, 6, 12),
        date(1999, 6, 13), date(2004, 6, 13), date(2009, 6, 7), date(2014, 5, 25),
        date(2019, 5, 26), date(2024, 6, 9),
    ],
}  # fmt: skip
#: The first election whose results by polling district can be downloaded.
_DISTRICTS_SINCE = 2013
_STATES = "states.csv"

_REGISTERED, _VOTERS = "Wahlberechtigte", "Wählende"
#: Blank votes are spoiled ones: nothing counts them apart, so neither is given.
_SPOILED, _EXPRESSED = "ungültige Stimmen", "gültige Stimmen/Sitze insgesamt"
_COUNTRY = "Deutschland"
#: The name that the party had, in the remarks.
_NAMED = re.compile(r"Parteiname [^:]*: *(.+)")
#: Other names of a party in the files of the polling districts.
_ALSO = {
    "lkr": "wir bürger",
    "partei der nichtwähler": "nichtwähler",
}
#: A party that a reader would not recognize.
_FRENCH = {"andere kwv": "Candidats sans parti"}
_LAND_NAMES = {code: name for name, (code, _) in LAENDER.items()}
#: Cities that are a Land: the files divide them in their own boroughs.
_CITIES = {"02", "11"}
_KREIS, _MUNICIPALITY = "40", "60"
_PLACE = ("Land", r"Regierungsbezirk|Reg\.-Bezirk", "Kreis", "Gemeinde")
_WITH_ANOTHER = re.compile(r"einschl\. Gemeinde|enthalten")


class GermanElectionsProvider(DataProvider):
    """The elections of the whole of Germany, from the federal returning officer.

    One file has every election by Land. Since 2013, those of the polling districts are added up
    by municipality and by Kreis.

    Many small municipalities count their postal votes together: they are left out, since nobody
    knows their own result. The Kreise have every vote.
    """

    site_url = SITE
    documentation_url: str
    publisher = "Die Bundeswahlleiterin"
    license = "Datenlizenz Deutschland – Namensnennung – Version 2.0"
    license_url = "https://www.govdata.de/dl-de/by-2-0"
    dataset_version = "latest"
    citation = "Die Bundeswahlleiterin, Wiesbaden, résultats additionnés par commune et par Kreis"

    def __init__(self, kind):
        self.kind = kind
        self.days = {day.year: day for day in _DAYS[kind]}
        folder = _KINDS[kind][2]
        self.name = f"german_elections_{kind}"
        self.display_name = f"Die Bundeswahlleiterin, {folder}"
        self.documentation_url = f"{SITE}/{folder}.html"
        # The pages of the past elections link to the file that has all of them.
        self.dataset_url = f"{SITE}/{folder}/{min(self.days)}.html"

    def fetch(self, dataset, path):
        folder = dataset.url.rpartition("/")[0]
        urls = {_STATES: find_file(dataset.url, rf"{self.kind}_ab\d\d_datenbank_ergebnisse\.csv")}
        for year in self.days:
            if year >= _DISTRICTS_SINCE:
                page = f"{folder}/{year}/ergebnisse/weitere-ergebnisse.html"
                urls[f"{year}.zip"] = find_file(page, rf"{self.kind}{year % 100}_wbz\.zip")
        return download_all(urls, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for year, election in _read_states(archive.read(_STATES)).items():
                if year not in self.days:
                    yield Rejection(str(year), "The day of this election is not known: add it.")
                    continue
                yield from self._read_election(year, election)
                if f"{year}.zip" in archive.namelist():
                    with zipfile.ZipFile(io.BytesIO(archive.read(f"{year}.zip"))) as files:
                        yield from _read_districts(self._code(year), election, files)

    def _code(self, year):
        return f"de-{_KINDS[self.kind][0]}-{year}"

    def _read_election(self, year, election):
        kind, name, _, note = _KINDS[self.kind]
        day = self.days[year]
        notes = [
            _SECOND_VOTES if self.kind == "btw" and year > 1949 else None,  # Only one vote then.
            note,
            _NOTES.get((self.kind, year)),
            _WITHOUT_BERLIN if year < 1990 else None,
        ]
        yield ElectionRecord(
            code=self._code(year),
            kind=kind,
            name=name.format(year=year),
            held_on=day,
            choices=tuple(
                ChoiceFact(code=code, name=election.names[code], affiliation=party(code))
                for code in sorted(election.names)
            ),
            note=" ".join(filter(None, notes)),
            **country_on(day),
        )
        for place, numbers in election.numbers.items():
            if place == _COUNTRY:
                where = country_on(day)
            else:
                where = {"place": LAENDER[place][0], "scheme": REGISTER}
            yield ResultRecord(
                election=self._code(year),
                label=place,
                votes=election.votes[place],
                registered=numbers[_REGISTERED],
                voters=numbers[_VOTERS],
                expressed=numbers[_EXPRESSED],
                **where,
            )


def find_file(page, name):
    """The address of the file of a page whose name is ``name``, a regular expression."""
    found = re.search(rf'dam/jcr/[^"/]+/{name}', download_text(page))
    if not found:
        raise DownloadError(f"{page}: no file is named {name}.")
    return f"{SITE}/{found[0]}"


@dataclass
class _Election:
    """The results of one year by Land."""

    #: By code of party, the name that it had.
    names: dict[str, str] = field(default_factory=dict)
    #: Other names that the files of the same election can use, with the code of the party.
    codes: dict[str, str] = field(default_factory=dict)
    numbers: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(dict))
    votes: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(dict))


def _read_states(content):
    rows = [row for row in _rows(content) if any(row)]
    first = next(n for n, row in enumerate(rows) if "Jahr der Wahl" in row)
    places, votes, units = rows[first : first + 3]
    columns = {}
    for n, (place, vote, unit) in enumerate(zip(places, votes, units, strict=True)):
        place = re.sub(r"\s", "", place)
        if unit == "Anzahl" and vote in ("Stimmen", "Zweitstimmen"):
            if place == _COUNTRY or place in LAENDER:
                columns[place] = n
    if len(columns) != 1 + len(LAENDER):
        raise ValueError(f"Not all the Länder have a column: {sorted(columns)}")
    elections = defaultdict(_Election)
    for row in rows[first + 3 :]:
        name, year, remark = row[:3]
        election = elections[int(year)]
        numbers = {place: _number(row[n]) for place, n in columns.items()}
        numbers = {place: number for place, number in numbers.items() if number is not None}
        if name in (_REGISTERED, _VOTERS, _SPOILED, _EXPRESSED):
            for place, number in numbers.items():
                election.numbers[place][name] = number
            continue
        if not numbers:  # Only its candidates could be voted for.
            continue
        code, named = code_of(name), _NAMED.search(remark)
        election.names[code] = _FRENCH.get(code) or (named[1] if named else name).strip()
        election.codes |= {code_of(one): code for one in (name, election.names[code])}
        for place, number in numbers.items():
            election.votes[place][code] = number
    return dict(sorted(elections.items()))


@dataclass
class _Count:
    """The polling districts of a place, added up."""

    numbers: Counter = field(default_factory=Counter)
    votes: Counter = field(default_factory=Counter)

    def add(self, numbers, votes):
        self.numbers.update(numbers)
        self.votes.update(votes)


def _read_districts(code, election, files):
    names, with_another = _read_names(files)
    columns, rows = _open_districts(files, election)
    counts, together = defaultdict(_Count), defaultdict(set)
    for row in rows:
        land, kreis, municipality = _places(*(row[n] for n in columns.place))
        numbers = {name: _number(row[n]) or 0 for name, n in columns.numbers.items()}
        votes = {name: _number(row[n]) or 0 for name, n in columns.votes.items()}
        counts[kreis].add(numbers, votes)
        counts[municipality].add(numbers, votes)
        # The same mark shows the places whose votes were counted together.
        if (mark := row[columns.postal]).strip("0"):
            together[kreis, mark].add(municipality)
        if columns.merged is not None and (mark := row[columns.merged]).strip("0"):
            together[land, mark].add(municipality)
    for places in together.values():
        if len(places) > 1:
            with_another |= places
    # Berlin and Hamburg are a Kreis too: the borders have no municipality of their own.
    with_another |= {f"{land}000000" for land in _CITIES}
    for place in sorted(counts.keys() - with_another):
        numbers = counts[place].numbers
        label = names.get(place, place)
        if numbers[_VOTERS] > numbers[_REGISTERED]:
            yield Rejection(f"{code}/{place}", f"More voters than registered in {label}.")
            continue
        listed = election.votes[_LAND_NAMES[place[:2]]]
        yield ResultRecord(
            election=code,
            place=place,
            scheme=REGISTER,
            label=label,
            votes={one: n for one, n in counts[place].votes.items() if one in listed},
            registered=numbers[_REGISTERED],
            voters=numbers[_VOTERS],
            expressed=numbers[_EXPRESSED],
        )


@dataclass(frozen=True, kw_only=True)
class _Columns:
    """Where each thing is in the rows of the polling districts."""

    #: Those of the codes of the place.
    place: list[int]
    numbers: dict[str, int]
    votes: dict[str, int]
    postal: int
    #: The polling districts with too few voters, counted with others. None before 2021.
    merged: int | None


def _open_districts(files, election):
    [name] = [
        name
        for name in files.namelist()
        if re.search(r"(Zweitstimmen.*|Ergebnisse)\.csv$", name, re.IGNORECASE)
    ]
    header, rows = _after_header(files.read(name), "Bezirksart")
    # Those of the first votes come before, and are told apart by what is removed here.
    titles = [re.sub(r"^Z_| - Zweitstimmen$", "", title) for title in header]
    expressed = _find(titles, r"[Gg]ültige?")
    votes = {}
    for n, title in enumerate(titles[expressed + 1 :], expressed + 1):
        if not title or "Wahlbezirks" in title:
            break
        code = code_of(title)
        code = election.codes.get(code) or election.codes.get(_ALSO.get(code))
        if code is None:
            raise ValueError(f"{name}: the party {title} is not in the results by Land.")
        votes[code] = n
    if missing := election.names.keys() - votes.keys():
        raise ValueError(f"{name}: no votes for {sorted(missing)}.")
    merged = r"Kennziffer (Urnen|zusammen-?gelegte Urnen)wahlbezirke.*"
    columns = _Columns(
        place=[_find(titles, title) for title in _PLACE],
        numbers={
            _REGISTERED: _find(titles, r"Wahlberechtigte( \(A\))?"),
            _VOTERS: _find(titles, r"(Wähler|Wählende)( \(B\))?"),
            _EXPRESSED: expressed,
        },
        votes=votes,
        postal=_find(titles, "Kennziffer Briefwahlzugehörigkeit"),
        merged=_find(titles, merged) if any(re.fullmatch(merged, t) for t in titles) else None,
    )
    return columns, rows


def _read_names(files):
    """The names of the Kreise and municipalities, and those whose votes include others."""
    [name] = [name for name in files.namelist() if name.endswith("eitband.csv")]
    header, rows = _after_header(files.read(name), "Satzart")
    columns = [_find(header, title) for title in _PLACE]
    names, with_another = {}, set()
    for row in rows:
        if row[0] not in (_KREIS, _MUNICIPALITY):
            continue
        _, kreis, municipality = _places(*(row[n] for n in columns))
        place = kreis if row[0] == _KREIS else municipality
        text = row[-2]  # Before the code of its kind.
        names[place] = re.sub(r" \(Wkr\. .*\)$", "", text)
        if _WITH_ANOTHER.search(text):
            with_another.add(place)
    for land in _CITIES:
        names[f"{land}000"] = _LAND_NAMES[land]
    return names, with_another


def _places(land, region, kreis, municipality):
    """The codes of the three levels that contain a polling district."""
    if land in _CITIES:
        region, kreis, municipality = "0", "00", "000"
    return land, f"{land}{region}{kreis}", f"{land}{region}{kreis}{municipality}"


def _after_header(content, title):
    """The titles of the columns, without line breaks, and the rows below."""
    rows = [row for row in _rows(content) if any(row)]
    first = next(n for n, row in enumerate(rows) if title in row)
    return [re.sub(r"\s+", " ", cell).strip() for cell in rows[first]], rows[first + 1 :]


def _find(titles, wanted):
    """The only column whose title is ``wanted``, a regular expression."""
    found = [n for n, title in enumerate(titles) if re.fullmatch(wanted, title)]
    if len(found) != 1:
        raise ValueError(f"{len(found)} columns are named {wanted}.")
    return found[0]


def _rows(content):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    return csv.reader(io.StringIO(text), delimiter=";")


def _number(text):
    """``31.207.620``, or None for a dash: nobody could vote for it there."""
    digits = text.strip().replace(".", "")
    return int(digits) if digits.isdigit() else None
