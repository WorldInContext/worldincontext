"""The presidential elections of the United States, from the MIT Election Data and Science Lab.

One file has the votes of every candidate by state since 1976, another those of the main ones by
county since 2000. Neither gives the number of voters.
"""

import csv
import io
import re
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from data_bridge import DataProvider
from django_elections.loading import AffiliationRef, ChoiceFact

from worldincontext.elections.records import ElectionRecord, ResultRecord, add_up
from worldincontext.population.records import ISO

from .files import download_gently, write_archive

REGISTER = "us-fips"
_COUNTRY = "USA"
_DATAVERSE = "https://dataverse.harvard.edu"
#: By dataset, the address of all its files as they were published, in the latest version, and the
#: name of the table to read, with the last year that it has: by state, then by county.
_FILES = tuple(
    (f"/api/access/dataset/:persistentId/?persistentId=doi:{doi}&format=original", re.compile(name))
    for doi, name in (
        ("10.7910/DVN/42MVDX", r"(^|/)1976-\d{4}-president\.csv$"),
        ("10.7910/DVN/VOQCHQ", r"(^|/)countypres_2000-\d{4}\.csv$"),
    )
)
#: Seconds between two requests: the site refuses those who ask too much.
_PAUSE = 5

#: Code of the choice that has the votes of all those who are not named.
OTHERS = "others"
#: A candidate with a smaller share of the votes of the country is among the others.
_NAMED_FROM = 0.001
#: By party, its name in French and its usual colour in the press.
_PARTIES = {
    "democrat": ("Parti démocrate", "#1F6FB2"),
    "republican": ("Parti républicain", "#C8242F"),
    "libertarian": ("Parti libertarien", "#E0B400"),
    "green": ("Parti vert", "#4C9A2A"),
    "reform": ("Parti de la réforme", "#7B4FA3"),
    "constitution": ("Parti de la Constitution", "#8A5A2B"),
    "american": ("Parti américain", "#8A5A2B"),
    "american-independent": ("Parti indépendant américain", "#B5651D"),
    "citizens": ("Parti des citoyens", "#4C9A2A"),
    "new-alliance": ("Parti de la nouvelle alliance", "#C2477F"),
    "socialist-workers": ("Parti socialiste des travailleurs", "#8E1B2F"),
    "socialism-liberation": ("Parti pour le socialisme et la libération", "#8E1B2F"),
    "natural-law": ("Parti de la loi naturelle", "#2AA5A0"),
    "independent": ("Sans parti", "#8E5BB5"),
    OTHERS: ("Divers partis", "#8A8F94"),
}
#: By last name, and year if two of them share it or if the party changed.
_CANDIDATES = {
    "CARTER": ("Jimmy Carter", "democrat"),
    "FORD": ("Gerald Ford", "republican"),
    "MCCARTHY": ("Eugene McCarthy", "independent"),
    "MACBRIDE": ("Roger MacBride", "libertarian"),
    "MADDOX": ("Lester Maddox", "american-independent"),
    ("ANDERSON", 1976): ("Thomas J. Anderson", "american"),
    "CAMEJO": ("Peter Camejo", "socialist-workers"),
    "REAGAN": ("Ronald Reagan", "republican"),
    "ANDERSON": ("John B. Anderson", "independent"),
    "CLARK": ("Ed Clark", "libertarian"),
    "COMMONER": ("Barry Commoner", "citizens"),
    "MONDALE": ("Walter Mondale", "democrat"),
    "BERGLAND": ("David Bergland", "libertarian"),
    ("BUSH", 2000): ("George W. Bush", "republican"),
    ("BUSH", 2004): ("George W. Bush", "republican"),
    "BUSH": ("George H. W. Bush", "republican"),
    "DUKAKIS": ("Michael Dukakis", "democrat"),
    "PAUL": ("Ron Paul", "libertarian"),
    "FULANI": ("Lenora Fulani", "new-alliance"),
    ("CLINTON", 2016): ("Hillary Clinton", "democrat"),
    "CLINTON": ("Bill Clinton", "democrat"),
    ("PEROT", 1992): ("Ross Perot", "independent"),
    "PEROT": ("Ross Perot", "reform"),
    "MARROU": ("Andre Marrou", "libertarian"),
    "DOLE": ("Bob Dole", "republican"),
    ("NADER", 1996): ("Ralph Nader", "green"),
    ("NADER", 2000): ("Ralph Nader", "green"),
    "NADER": ("Ralph Nader", "independent"),
    "BROWNE": ("Harry Browne", "libertarian"),
    "PHILLIPS": ("Howard Phillips", "constitution"),
    "HAGELIN": ("John Hagelin", "natural-law"),
    "GORE": ("Al Gore", "democrat"),
    "BUCHANAN": ("Pat Buchanan", "reform"),
    "KERRY": ("John Kerry", "democrat"),
    "BADNARIK": ("Michael Badnarik", "libertarian"),
    "OBAMA": ("Barack Obama", "democrat"),
    "MCCAIN": ("John McCain", "republican"),
    "BARR": ("Bob Barr", "libertarian"),
    "BALDWIN": ("Chuck Baldwin", "constitution"),
    "MCKINNEY": ("Cynthia McKinney", "green"),
    "ROMNEY": ("Mitt Romney", "republican"),
    "JOHNSON": ("Gary Johnson", "libertarian"),
    "STEIN": ("Jill Stein", "green"),
    "TRUMP": ("Donald Trump", "republican"),
    "MCMULLIN": ("Evan McMullin", "independent"),
    "CASTLE": ("Darrell Castle", "constitution"),
    "BIDEN": ("Joe Biden", "democrat"),
    "JORGENSEN": ("Jo Jorgensen", "libertarian"),
    "HAWKINS": ("Howie Hawkins", "green"),
    "HARRIS": ("Kamala Harris", "democrat"),
    "KENNEDY": ("Robert F. Kennedy Jr.", "independent"),
    "OLIVER": ("Chase Oliver", "libertarian"),
    "DE LA CRUZ": ("Claudia De la Cruz", "socialism-liberation"),
}
#: Ballots that are not votes. Some states count the names written by hand with the blank ones.
_NOT_VOTES = re.compile(r"(BLANK|VOID|OVER ?|UNDER ?|SPOILED)( ?VOTES?\b.*)?|TOTAL VOTES CAST")
_ALASKA = "02"
#: The board of Kansas City counts the part of the city that is in this county.
_KANSAS_CITY, _JACKSON = "KANSAS CITY", "29095"
#: Codes that the file keeps after their county got a new one.
_RECODED = {("46113", 2024): "46102"}
#: A missing number, or the code of what is in no county.
_UNKNOWN = "NA"

_NOTE = "Le président est élu par les grands électeurs des États, et non par le total des voix."
_LOSERS = {2000: "Al Gore", 2016: "Hillary Clinton"}
_LEFT_OUT = (
    "Quelques États ne nomment pas les petits candidats : leurs voix sont alors avec les autres."
)
_BY_COUNTY = (
    "Par comté, seuls les principaux candidats sont séparés. L'Alaska compte par district, et non "
    "par comté."
)


class UsElectionsProvider(DataProvider):
    name = "us_elections"
    display_name = "MIT Election Data and Science Lab"
    site_url = "https://electionlab.mit.edu/data"
    documentation_url = "https://doi.org/10.7910/DVN/VOQCHQ"
    publisher = "MIT Election Data and Science Lab"
    license = "CC0 1.0"
    license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    dataset_version = "latest"
    dataset_url = _DATAVERSE
    citation = (
        "MIT Election Data and Science Lab, U.S. President 1976–2024, "
        "https://doi.org/10.7910/DVN/42MVDX ; County Presidential Election Returns 2000–2024, "
        "https://doi.org/10.7910/DVN/VOQCHQ"
    )

    def fetch(self, dataset, path):
        tables = {}
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "files.zip"
            for address, wanted in _FILES:
                download_gently(f"{dataset.url}{address}", file, _PAUSE)
                with zipfile.ZipFile(file) as archive:
                    name = _find(archive, wanted)
                    tables[Path(name).name] = archive.read(name)
        return write_archive(tables, path)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            states, counties = (_by_year(archive, wanted) for _, wanted in _FILES)
        for year, rows in sorted(states.items()):
            yield from _Election(year, rows).read(rows, counties.get(year, []))


def election_day(year):
    """The Tuesday that follows the first Monday of November."""
    first = date(year, 11, 1)
    return first + timedelta(days=(0 - first.weekday()) % 7 + 1)


def _find(archive, wanted):
    [name] = filter(wanted.search, archive.namelist())
    return name


def _by_year(archive, wanted):
    text = archive.read(_find(archive, wanted)).decode("utf-8-sig")
    years = defaultdict(list)
    # The same row is there twice for some counties.
    for row in dict.fromkeys(tuple(row.items()) for row in csv.DictReader(io.StringIO(text))):
        years[int(dict(row)["year"])].append(dict(row))
    return years


def _number(text):
    return 0 if text in ("", _UNKNOWN) else int(float(text))


class _Election:
    """One year: who is named, by last name as in the file of the states."""

    def __init__(self, year, rows):
        self.year = year
        self.code = f"us-presidential-{year}"
        last_names = {row["candidate"].partition(",")[0] for row in rows if "," in row["candidate"]}
        self.names = sorted(filter(None, last_names), key=len, reverse=True)
        votes = Counter()
        for row in rows:
            votes[self._who(row["candidate"])] += _number(row["candidatevotes"])
        least = _NAMED_FROM * votes.total()
        self.names = [name for name in self.names if votes[name] >= least]
        self.choices = {name: _choice(name, year) for name in self.names}
        self.choices[OTHERS] = _choice(OTHERS, year)
        #: By party, the last name of its candidate. Some rows only have the party.
        self.of_party = {
            choice.affiliation.code: name
            for name, choice in self.choices.items()
            if choice.affiliation and choice.affiliation.code in ("green", "libertarian")
        }

    def _who(self, candidate):
        """The last name that is in the name of a candidate, written in many ways."""
        for name in self.names:
            if re.search(rf"\b{re.escape(name)}\b", candidate):
                return name
        return OTHERS

    def _votes(self, rows):
        votes = Counter()
        for row in rows:
            candidate = row["candidate"].strip()
            if _NOT_VOTES.fullmatch(candidate):
                continue
            name = self._who(candidate)
            if candidate in ("", "OTHER"):
                party = row.get("party_detailed", row.get("party"))
                name = self.of_party.get(party.casefold(), OTHERS)
            votes[self.choices[name].code] += _number(row["candidatevotes"])
        return dict(votes)

    def read(self, states, counties):
        notes = [
            _NOTE,
            f"{_LOSERS[self.year]} a eu plus de voix, mais a perdu."
            if self.year in _LOSERS
            else "",
            _LEFT_OUT,
            _BY_COUNTY if counties else "",
        ]
        yield ElectionRecord(
            code=self.code,
            kind="presidential",
            name=f"Élection présidentielle américaine de {self.year}",
            held_on=election_day(self.year),
            choices=tuple(self.choices.values()),
            note=" ".join(filter(None, notes)),
            place=_COUNTRY,
        )
        by_state = defaultdict(list)
        for row in states:
            by_state[row["state_fips"].zfill(2), row["state"].title()].append(row)
        results = [
            self._result(place, REGISTER, *found)
            for (place, *found) in (
                (code, label, rows) for (code, label), rows in sorted(by_state.items())
            )
        ]
        yield ResultRecord(
            election=self.code, place=_COUNTRY, scheme=ISO, label="United States", **add_up(results)
        )
        yield from results
        yield from self._read_counties(counties)

    def _result(self, place, scheme, label, rows):
        votes = self._votes(rows)
        return ResultRecord(
            election=self.code,
            place=place,
            scheme=scheme,
            label=label,
            votes=votes,
            expressed=sum(votes.values()),
        )

    def _read_counties(self, rows):
        counties, labels = defaultdict(list), {}
        for row in rows:
            code = row["county_fips"].zfill(5)
            if row["county_name"] == _KANSAS_CITY:
                code = _JACKSON
            else:
                labels[code] = f"{row['county_name'].title()}, {row['state_po']}"
            # Votes from abroad and the like belong to no county.
            if not code.endswith(_UNKNOWN) and not code.startswith(_ALASKA):
                counties[_RECODED.get((code, self.year), code), row["county_name"]].append(row)
        parts = defaultdict(list)
        for (code, _), found in sorted(counties.items()):
            # Some counties have their votes by way of voting, with the total or without it.
            totals = [row for row in found if row["mode"] == "TOTAL"]
            parts[code] += totals or found
        for code, found in parts.items():
            result = self._result(code, REGISTER, labels.get(code, code), found)
            if result.expressed:
                yield result


def _choice(name, year):
    if name == OTHERS:
        known, party = "Autres candidats", OTHERS
    else:
        known, party = _CANDIDATES.get((name, year)) or _CANDIDATES.get(name, (name.title(), None))
    affiliation = None
    if party:
        label, color = _PARTIES[party]
        affiliation = AffiliationRef(scheme="us-party", code=party, name=label, color=color)
    return ChoiceFact(code=name.casefold().replace(" ", "-"), name=known, affiliation=affiliation)
