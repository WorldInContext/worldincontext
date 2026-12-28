"""The recorded votes of the German Bundestag, from the lists it publishes after each one.

Nothing private is read: the file of the members also gives their birth, religion and family, and
the lists sometimes say why someone was away.
"""

import html
import io
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from functools import cache
from html.parser import HTMLParser
from itertools import count
from zoneinfo import ZoneInfo

import openpyxl
import pypdf
import xlrd
from data_bridge import DataProvider, DownloadError, Rejection
from defusedxml import ElementTree
from django_parliament.loading import (
    BallotFact,
    CastVote,
    GroupCount,
    GroupFact,
    LegislatureFact,
    Person,
    PersonFact,
    SittingFact,
)
from django_parliament.models import Ballot, Position, Sitting

from .files import download_all, download_text

#: The chamber, and who gives the identifiers of its members.
CHAMBER = "bundestag"
_SITE = "https://www.bundestag.de"
_TIMEZONE = ZoneInfo("Europe/Berlin")
_LIST = f"{_SITE}/ajax/filterlist/de/parlament/plenum/abstimmung/liste/462112-462112"
_PEOPLE = f"{_SITE}/resource/blob/472878/MdB-Stammdaten.zip"
_PAGE = 30
#: Closer requests get empty files, then a page that only a browser passes. Do not go faster.
PAUSE = 1
#: The lists of so many votes are asked again each time, in case they were corrected.
_LATEST = 10
#: The lists of the reports of the debates. Older terms only have one large text, without speakers.
_REPORTS = {19: "543410-543410", 20: "866354-866354", 21: "1058442-1058442"}
_REPORT = re.compile(r"der\s+(\d+)\.\s+Sitzung\s+von\s+\w+,\s+dem\s+(\d+\s*\.\s*[^\W\d]+\s*\d{4})")
#: The site never gives more at once.
_REPORTS_PAGE = 10
#: The first day of each electoral term, from the first one with lists that can be read.
TERMS = {
    17: date(2009, 10, 27),
    18: date(2013, 10, 22),
    19: date(2017, 10, 24),
    20: date(2021, 10, 26),
    21: date(2025, 3, 25),
}
_MONTHS = (
    "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
    "Oktober", "November", "Dezember",
)  # fmt: skip
_COLUMNS = {
    "ja": Position.FOR,
    "nein": Position.AGAINST,
    "Enthaltung": Position.ABSTENTION,
    "ungültig": Position.NOT_VOTING,
    "nichtabgegeben": Position.NOT_VOTING,
}
#: How the lists write the groups, over the years, without spaces nor case.
_GROUPS = {
    "cdu/csu": ("CDU/CSU", "CDU/CSU"),
    "spd": ("SPD", "SPD"),
    "fdp": ("FDP", "FDP"),
    "afd": ("AfD", "Alternative für Deutschland"),
    "bsw": ("BSW", "Bündnis Sahra Wagenknecht"),
    "dielinke": ("Die Linke", "Die Linke"),
    "bü90/gr": ("Grüne", "Bündnis 90/Die Grünen"),
    "bündnis90/diegrünen": ("Grüne", "Bündnis 90/Die Grünen"),
    "fraktionslos": ("Fraktionslos", "Fraktionslos"),
}
#: Members whose name in the lists is no longer the one in the file of the members.
_RENAMED = {
    ("Agnes", "Brugger"): ("Agnieszka", "Brugger"),
    ("Michaela", "Engelmeier-Heite"): ("Michaela", "Engelmeier"),
    ("Susanne", "Kickbusch"): ("Susanne", "Kieckbusch"),
}
#: More than half of the votes is not enough for these: the result is only given when it is sure.
_TWO_THIRDS = re.compile(r"Änderung des Grundgesetzes", re.IGNORECASE)
_ALL_MEMBERS = re.compile(r"Einspruch|Vertrauen|Artikel 68", re.IGNORECASE)
_TITLE = re.compile(
    r"Abgegebene Stimmen insgesamt:\s*\d+\s*(.*?)\s*Nicht abgegebene Stimmen", re.DOTALL
)
_DAY = re.compile(r"(\d{1,2})\s*\.\s*([^\W\d]+)\s*(\d{4})")


class BundestagProvider(DataProvider):
    """The members, groups and recorded votes of one electoral term."""

    name = "bundestag"
    display_name = "Bundestag"
    site_url = f"{_SITE}/parlament/plenum/abstimmung/liste"
    documentation_url = f"{_SITE}/services/opendata"
    publisher = "Deutscher Bundestag"
    license = "Données ouvertes du Bundestag, source à citer"
    license_url = f"{_SITE}/services/opendata"
    dataset_url = _LIST

    def __init__(self, term):
        self.term = term
        self.start, self.end = TERMS[term], TERMS.get(term + 1)
        super().__init__(name=f"bundestag_{term}", display_name=f"Bundestag, {term}. Wahlperiode")
        self.dataset_version = str(term)
        self.citation = f"Deutscher Bundestag, namentliche Abstimmungen, {term}. Wahlperiode"

    def fetch(self, dataset, path, former=None):
        """``former`` is the archive of the last time: only what may have changed is asked again."""
        urls, fresh = {"people": _PEOPLE}, ["people"]
        for position, entry in enumerate(self._list(dataset.url)):
            names = {url.rpartition("/blob/")[2]: url for url in entry}
            urls |= names
            if position < _LATEST:
                fresh += names
        days = {number: day for number, day, _ in list_reports(self.term) if day}
        texts = {"sittings": "\n".join(f"{number} {days[number]}" for number in sorted(days))}
        return download_all(urls, path, texts=texts, pause=PAUSE, former=former, fresh=fresh)

    def _list(self, address):
        """The files of each vote of the term. The list starts with the latest one."""
        for offset in count(0, _PAGE):
            parser = _ListParser()
            url = f"{address}?limit={_PAGE}&noFilterSet=true&offset={offset}"
            parser.feed(download_text(url, pause=PAUSE))
            if not parser.entries:
                if not offset:
                    raise DownloadError(f"{address}: no vote is listed.")
                return
            for day, files in parser.entries:
                day = _read_day(day)
                if day and day < self.start:
                    return
                # The votes of the last days of a term were listed after it.
                if any(file.endswith((".xls", ".xlsx")) for file in files) and (
                    day is None or self.end is None or day <= self.end
                ):
                    yield files

    def read(self, path):
        with zipfile.ZipFile(path) as files:
            with zipfile.ZipFile(io.BytesIO(files.read("people"))) as archive:
                [name] = [name for name in archive.namelist() if name.endswith("STAMMDATEN.XML")
                          and not name.startswith("__")]  # fmt: skip
                members = _Members(archive.read(name), str(self.term))
            yield LegislatureFact(
                chamber=CHAMBER,
                code=str(self.term),
                name=f"{self.term}. Wahlperiode",
                starts_on=self.start,
                ends_on=date.fromordinal(self.end.toordinal() - 1) if self.end else None,
            )
            for code, name in sorted(members.names.items()):
                yield PersonFact(scheme=CHAMBER, code=code, name=name)
            yield from self._read_ballots(files, members)

    def _read_ballots(self, files, members):
        covers = {}
        for name in files.namelist():
            cover = _read_cover(files.read(name)) if name.endswith(".pdf") else None
            # Each term counts its sittings from 1.
            if cover and self.start <= cover["day"] <= (self.end or date.max):
                cover["url"] = f"{_SITE}/resource/blob/{name}"
                covers[cover["sitting"], cover["number"]] = cover
        groups, seen = {}, set()
        listed = (line.split() for line in files.read("sittings").decode().splitlines())
        sittings = {int(number): date.fromisoformat(day) for number, day in listed}
        ballots = []
        person, to_vote = cache(Person), cache(CastVote)
        for name in sorted(files.namelist()):
            if not name.endswith((".xls", ".xlsx")):
                continue
            try:
                rows = _read_sheet(files.read(name))
                term, *key = _key(rows)
            except Exception as error:  # Both libraries raise many kinds.
                yield Rejection(f"ballot/{name}", f"Unreadable: {error!r}")
                continue
            if term != self.term:
                continue
            cover = covers.get(tuple(key))
            code = "-".join(map(str, (term, *key)))
            if cover is None or code in seen:
                reason = "Two files for the same vote." if cover else "No page gives its subject."
                yield Rejection(f"ballot/{name}", reason)
                continue
            try:
                ballot = self._read_ballot(code, cover, rows, members, groups, person, to_vote)
            except (KeyError, ValueError) as error:  # Such as a group that is not known yet.
                yield Rejection(f"ballot/{name}", f"Unreadable: {error!r}")
                continue
            seen.add(code)
            sittings.setdefault(key[0], cover["day"])
            ballots.append(ballot)
        yield from groups.values()
        for number, day in sorted(sittings.items()):
            yield SittingFact(
                chamber=CHAMBER,
                code=f"{self.term}-{number}",
                title=f"{number}. Sitzung",
                starts_at=datetime(day.year, day.month, day.day, 12, tzinfo=_TIMEZONE),
                time_known=False,
                status=Sitting.Status.CONFIRMED,
            )
        yield from ballots

    def _read_ballot(self, code, cover, rows, members, groups, person, to_vote):
        tallies, votes = defaultdict(Counter), {}
        for row in rows:
            position, invalid = _read_position(row)
            short, name = _GROUPS[_simplify_group(row["Fraktion/Gruppe"])]
            group = f"{self.term}-{short}"
            groups[group] = GroupFact(
                chamber=CHAMBER,
                legislature=str(self.term),
                code=group,
                name=name,
                short_name=short,
            )
            tallies[group][position] += 1
            found = members.find(row["Vorname"], row["Name"])
            # Someone unknown is counted with their group, but never taken for someone else.
            if found:
                votes[found] = to_vote(
                    person=person(CHAMBER, found),
                    position=position,
                    group=group,
                    reason="Vote nul" if invalid else "",
                )
        return BallotFact(
            chamber=CHAMBER,
            legislature=str(self.term),
            code=code,
            number=cover["number"],
            held_on=cover["day"],
            title=cover["title"],
            # Its result is that of the advice, which is often to refuse the motion that it names.
            kind="Avis de commission" if cover["title"].startswith("Beschlussempf") else "",
            outcome=_outcome(cover, len(rows)),
            detail=Ballot.Detail.FULL,
            sitting=f"{self.term}-{cover['sitting']}",
            votes_for=cover["for"],
            votes_against=cover["against"],
            abstentions=cover["abstentions"],
            url=cover["url"],
            groups=tuple(_count(group, tally) for group, tally in sorted(tallies.items())),
            votes=tuple(votes[member] for member in sorted(votes)),
        )


def list_reports(term):
    """The number, the day and the address of each report of the debates, the latest first."""
    if term not in _REPORTS:
        return
    address = f"{_SITE}/ajax/filterlist/de/services/opendata/{_REPORTS[term]}"
    for offset in count(0, _REPORTS_PAGE):
        page = download_text(
            f"{address}?limit={_REPORTS_PAGE}&noFilterSet=true&offset={offset}", pause=PAUSE
        )
        urls = re.findall(rf'"({_SITE}/resource/blob/\d+/{term}(\d+)\.xml)"', page)
        if not urls:
            if not offset:
                raise DownloadError(f"{address}: no report is listed.")
            return
        text = html.unescape(re.sub(r"<[^>]*>", " ", page))
        days = {int(number): _read_day(day) for number, day in _REPORT.findall(text)}
        for url, number in dict.fromkeys(urls):  # Each one has two links.
            yield int(number), days.get(int(number)), url


class _ListParser(HTMLParser):
    """The day and the files of each row of the list."""

    def __init__(self):
        super().__init__()
        self.entries = []

    def handle_starttag(self, tag, attributes):
        if tag == "tr":
            self.entries.append(["", []])
        elif tag == "a" and self.entries:
            url = dict(attributes).get("href") or ""
            if url.startswith(f"{_SITE}/resource/blob/"):
                self.entries[-1][1].append(url)

    def handle_data(self, data):
        if self.entries and not self.entries[-1][0]:
            self.entries[-1][0] = data.strip()


class _Members:
    """The members of a term, whom the lists only name."""

    def __init__(self, content, term):
        self.names, self.known = {}, defaultdict(set)
        for member in ElementTree.fromstring(content).iter("MDB"):
            if term not in {item.text for item in member.iterfind("WAHLPERIODEN/WAHLPERIODE/WP")}:
                continue
            code = member.findtext("ID")
            for item in member.iterfind("NAMEN/NAME"):  # The last one is that of today.
                given, family, prefix, title, place = (
                    item.findtext(tag) or ""
                    for tag in ("VORNAME", "NACHNAME", "PRAEFIX", "ADEL", "ORTSZUSATZ")
                )
                self.names[code] = " ".join(filter(None, (given, title, prefix, family)))
                for parts in ((family,), (prefix, family), (title, family),
                              (title, prefix, family), (family, prefix), (family, title, prefix),
                              (family, place)):  # fmt: skip
                    self.known[_simplify("".join(parts))].add((code, _simplify(given)))
        self.find = cache(self._find)

    def _find(self, given, family):
        """Their code, or None in doubt."""
        given, family = _RENAMED.get((given, family), (given, family))
        given, family = _simplify(given), _simplify(re.sub(r"\(.*?\)", "", family))
        people = self.known.get(family, ())
        found = {code for code, name in people if name == given}
        # One of several given names.
        found = found or {code for code, name in people if name in given or given in name}
        return found.pop() if len(found) == 1 else None


def _simplify(text):
    """Only the letters, without case nor accents."""
    letters = unicodedata.normalize("NFD", (text or "").replace("ß", "ss")).upper()
    return "".join(letter for letter in letters if "A" <= letter <= "Z")


def _simplify_group(text):
    text = re.sub(r"[\s`´'.]", "", text).lower()
    return "fraktionslos" if text.startswith("fraktionslos") else text


def _read_day(text):
    found = _DAY.search(text)
    if not found or found[2] not in _MONTHS:
        return None
    return date(int(found[3]), _MONTHS.index(found[2]) + 1, int(found[1]))


def _read_cover(content):
    """What the first page of a list says of the vote, or None if it is not such a list."""
    try:
        text = pypdf.PdfReader(io.BytesIO(content)).pages[0].extract_text()
    except Exception:  # The library raises many kinds. Without its page, the vote is set aside.
        return None
    numbers = {
        name: re.search(pattern, text)
        for name, pattern in {
            "sitting": r"(\d+)\.\s*Sitzung",
            "number": r"Abstimmung\s+Nr\.?:?\s*(\d+)",
            "for": r"Ja-Stimmen:\s*(\d+)",
            "against": r"Nein-Stimmen:\s*(\d+)",
            "abstentions": r"Enthaltungen:\s*(\d+)",
        }.items()
    }
    day, title = re.search(r"\bam\s+\w+,\s*(?:den\s+)?(.*)", text), _TITLE.search(text)
    day = _read_day(day[1]) if day else None
    if not (day and title and title[1] and all(numbers.values())):
        return None
    return {
        "day": day,
        "title": " ".join(title[1].split()),
        **{name: int(found[1]) for name, found in numbers.items()},
    }


def _read_sheet(content):
    """The members of a list, by column. The first years are in the old format of Excel."""
    if content.startswith(b"PK"):
        rows = openpyxl.load_workbook(io.BytesIO(content), read_only=True).worksheets[0].values
        rows = [list(row) for row in rows]
    else:
        sheet = xlrd.open_workbook(file_contents=content, logfile=io.StringIO()).sheet_by_index(0)
        rows = [sheet.row_values(position) for position in range(sheet.nrows)]
    header = [str(name).strip() for name in rows[0]]
    # The remarks are not read: some say why a member is away.
    return [row for row in (dict(zip(header, row, strict=False)) for row in rows[1:])
            if row["Name"]]  # fmt: skip


def _key(rows):
    """The term, the sitting and the number of a vote. A few rows have typing errors."""
    columns = ("Wahlperiode", "Sitzungnr", "Abstimmnr")
    keys = Counter(tuple(int(row[column]) for column in columns) for row in rows)
    return keys.most_common(1)[0][0]


def _read_position(row):
    """The position, and whether the vote was invalid."""
    [column] = [column for column in _COLUMNS if int(row[column] or 0)]
    return _COLUMNS[column], column == "ungültig"


def _outcome(cover, members):
    in_favour, against = cover["for"], cover["against"]
    if in_favour <= against:
        return Ballot.Outcome.REJECTED
    if _TWO_THIRDS.search(cover["title"]):
        enough = in_favour * 3 >= members * 2
    else:
        enough = not _ALL_MEMBERS.search(cover["title"]) or in_favour * 2 > members
    return Ballot.Outcome.ADOPTED if enough else Ballot.Outcome.UNKNOWN


def _count(group, tally):
    cast = Counter({position: tally[position] for position in tally})
    del cast[Position.NOT_VOTING]
    ranked = cast.most_common(2)
    clear = ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1])
    return GroupCount(
        group=group,
        position=ranked[0][0] if clear else "",
        members=sum(tally.values()),
        votes_for=tally[Position.FOR],
        votes_against=tally[Position.AGAINST],
        abstentions=tally[Position.ABSTENTION],
    )
