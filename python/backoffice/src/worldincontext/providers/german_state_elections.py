import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import pypdf
from data_bridge import DataProvider, Rejection, download
from django_elections.loading import ChoiceFact

from worldincontext.politics.elections.records import ElectionRecord, ResultRecord

from .german_elections import SITE, find_file
from .german_parties import code_of, party
from .german_places import LAENDER, REGISTER

_CHAPTER = re.compile(r"\s*3\.\d+\s+Wahlberechtigte, Wähl\w+, Stimmabgabe und Sitzverteilung")
_HEADING = re.compile(r"Wahl( [^\d]*?)? am (\d\d)\.(\d\d)\.(\d{4})")
#: A name, a number, a share and seats: two such tables can stand side by side.
_LINE = re.compile(
    r"(?P<name>\S.*?)\s{2,}(?P<number>\d[\d.]*|–)\s+(?P<share>\d[\d,]*|X|–)\s+(?:\d+|X|–)(?=\s{2}|$)"
)
#: A line of the lists of the parties: short name, full name, remark.
_PARTY = re.compile(r"(\S.*?)\s{2,}–?(\S.*?)\s{2,}\S")
_REGISTERED, _VOTERS = "Wahlberechtigte", "Wählende"
_EXPRESSED = "Gültige Stimmen"
#: Lines that are not those of a party.
_OTHERS = {
    "Gesamtstimmen",
    "Ungültige Stimmen",
    "Ausgefallene Stimmen",
    "Ungültige Stimmzettel",
    "Gültige Stimmzettel",
}
_AMONG = "davon:"
_NO_PARTY = "wgr./einzelbew."
#: Small parties of other Länder had the same name as that of Bavaria.
_ONLY_IN_BAVARIA = {"csu", "bp"}
#: The three Länder that Baden-Württemberg replaced had their own elections.
_FORMER = "im ehemaligen Land"
_MERGED = date(1952, 3, 9)
#: The document gives the heading of 1991 to the election that followed it.
_MISTAKEN = {("Hamburg", date(1991, 6, 2)): date(1993, 9, 19)}
_SEVERAL_VOTES = "Chaque électeur avait plusieurs voix : il y a plus de voix que de votants."


@dataclass
class _Table:
    """One election, as the document prints it."""

    land: str
    held_on: date
    heading: str
    #: Its first column in the text.
    start: int
    numbers: dict[str, int] = field(default_factory=dict)
    votes: dict[str, int] = field(default_factory=dict)


class GermanStateElectionsProvider(DataProvider):
    """The elections of the parliaments of the Länder since 1946, only for each whole Land.

    The federal returning officer only publishes them in a document to read. Each table is kept
    if its votes add up to its own total.
    """

    name = "german_state_elections"
    display_name = "Die Bundeswahlleiterin, Landtagswahlen"
    site_url = f"{SITE}/service/landtagswahlen.html"
    documentation_url = site_url
    publisher = "Die Bundeswahlleiterin"
    license = "Réutilisation permise avec la source"
    license_url = f"{SITE}/info/impressum.html"
    dataset_version = "latest"
    dataset_url = site_url
    citation = "Die Bundeswahlleiterin, Ergebnisse früherer Landtagswahlen"

    def fetch(self, dataset, path):
        return download(find_file(dataset.url, r"ltw_erg_gesamt\.pdf"), path)

    def read(self, path):
        tables, names = _read_document(path)
        for table in tables:
            if table.heading.startswith(_FORMER) and table.held_on < _MERGED:
                continue
            place, where = LAENDER[table.land]
            key = f"{table.land}/{table.held_on}"
            total = table.numbers.get(_EXPRESSED)
            if not table.votes or sum(table.votes.values()) != total:
                yield Rejection(key, f"The votes do not add up to {total}.")
                continue
            code = f"de-regional-{place}-{table.held_on}"
            voters = table.numbers.get(_VOTERS)
            several = voters is not None and total > voters
            yield ElectionRecord(
                code=code,
                kind="regional",
                name=f"Élections régionales de {table.held_on.year} {where}",
                held_on=table.held_on,
                choices=tuple(
                    _choice(name, table.land, names.get((table.land, code_of(name))))
                    for name in sorted(table.votes)
                ),
                note=_SEVERAL_VOTES if several else "",
                place=place,
                scheme=REGISTER,
            )
            yield ResultRecord(
                election=code,
                place=place,
                scheme=REGISTER,
                label=table.land,
                votes={code_of(name): number for name, number in table.votes.items()},
                registered=table.numbers.get(_REGISTERED),
                voters=voters,
                expressed=total,
            )


def _choice(name, land, whole_name):
    is_another = code_of(name) in _ONLY_IN_BAVARIA and land != "Bayern"
    known = None if is_another else party(name)
    if code_of(name) == _NO_PARTY:
        text = "Groupes d'électeurs et candidats sans parti"
    elif known or not whole_name or code_of(name) == code_of(whole_name):
        text = name
    else:
        text = f"{name} ({whole_name})"
    return ChoiceFact(code=code_of(name), name=text[:300], affiliation=known)


def _read_document(path):
    """The tables of elections, and the whole name of each party by Land."""
    tables, names = [], {}
    for page in pypdf.PdfReader(path).pages:
        text = page.extract_text(extraction_mode="layout").replace(_AMONG, " " * len(_AMONG))
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines or not _CHAPTER.match(lines[0]):
            continue
        land = lines[1].strip()
        headings, current = [], []
        for n, line in enumerate(lines):
            if found := list(_HEADING.finditer(line)):
                headings = found
            elif line.startswith(_REGISTERED):
                starts = [found.start() for found in re.finditer(_REGISTERED, line)]
                current = [
                    _table(land, heading, start)
                    for heading, start in zip(headings, starts, strict=True)
                ]
                tables += current
            elif "Volle Bezeichnung" in line:
                for row in lines[n + 1 :]:
                    if found := _PARTY.match(row):
                        names[land, code_of(found[1])] = found[2]
                break
            for cell in _LINE.finditer(line):
                table = [one for one in current if one.start <= cell.start() + 3][-1:]
                if table:
                    _add(table[0], cell["name"], cell["number"])
    days = Counter((table.land, table.held_on) for table in tables)
    for table in tables:  # The latest ones come first.
        if days[key := (table.land, table.held_on)] > 1 and key in _MISTAKEN:
            table.held_on = _MISTAKEN[key]
            break
    for table in tables:
        table.votes = {
            _without_note(name, table.land, names): votes for name, votes in table.votes.items()
        }
    return tables, names


def _without_note(name, land, names):
    """``SpB1`` is SpB with a note, but ``AB 2000`` is a name."""
    if (land, code_of(name)) not in names and (land, code_of(name[:-1])) in names:
        return name[:-1]
    return name


def _table(land, heading, start):
    day = date(*(int(heading[n]) for n in (4, 3, 2)))
    return _Table(land, day, (heading[1] or "").strip(), start)


def _add(table, name, number):
    # A note can follow the name, as in "Gültige Stimmen1".
    title = name.rstrip("¹²³0123456789")
    title = _VOTERS if title == "Wähler" else title
    number = int(number.replace(".", "")) if number != "–" else 0
    if title in (_REGISTERED, _VOTERS, _EXPRESSED):
        if number > 9:  # Else a note in place of the number.
            table.numbers[title] = number
    elif title not in _OTHERS:
        table.votes[name] = table.votes.get(name, 0) + number
