"""The Senate of France, from the databases it publishes every day.

Nothing private is read: only the identifier, the name and the group of the senators.
"""

import csv
import io
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from functools import cache, partial
from zoneinfo import ZoneInfo

from data_bridge import DataProvider, Rejection, RemoteFile
from django_parliament.loading import (
    BallotFact,
    CastVote,
    GroupCount,
    GroupFact,
    Item,
    LegislatureFact,
    Person,
    PersonFact,
    SittingFact,
    Step,
    TextFact,
)
from django_parliament.models import Ballot, Position, Sitting, Text, TextStep

from . import french_laws
from .files import download_all
from .html_text import to_text

#: The chamber, and who gives the identifiers of its members.
CHAMBER = "senat"
_SITE = "https://www.senat.fr"
_TIMEZONE = ZoneInfo("Europe/Paris")
_FILES = {
    "texts": "dosleg/dosleg.zip",
    "debates": "debats/debats.zip",
    "groups": "senateurs/ODSEN_HISTOGROUPES.csv",
}
#: The columns that are read of each table.
_TABLES = {
    "texts": {
        "loi": (
            "loicod", "typloicod", "signet", "loient", "motclef", "etaloicod", "numero", "objet",
            "date_loi", "loidatjo", "url_jo", "proaccdat", "saisine_date", "saisine_par",
            "date_decision", "deccoccod", "deccocurl",
        ),
        "typloi": ("typloicod", "typloilib", "typloigen"),
        "lecture": ("lecidt", "loicod", "typleccod", "leccom"),
        "lecass": ("lecassidt", "lecidt", "ordreass"),
        "typlec": ("typleccod", "typlecord"),
        "deccoc": ("deccoccod", "deccoclib"),
        "oritxt": ("oritxtcod", "oritxtlib", "oriordre", "codass", "oritxtlibfem", "oritxtado"),
        "texte": ("oritxtcod", "typtxtcod", "typurl", "lecassidt", "texurl", "txtoritxtdat"),
        # ``lecidt`` is that of ``lecass``, in spite of its name.
        "date_seance": ("code", "lecidt", "date_s"),
        "scr": (
            "sesann", "scrnum", "code", "scrint", "scrdat",
            "scrpou", "scrcon", "scrvot", "scrsuf", "scrmaj",
        ),
        "votsen": ("sesann", "scrnum", "senmat", "posvotcod", "stavotidt"),
    },
    "debates": {"debats": ("datsea", "estcongres")},
}  # fmt: skip
_POSITIONS = {
    "1": Position.FOR,
    "2": Position.AGAINST,
    "3": Position.ABSTENTION,
    "4": Position.NOT_VOTING,
}
_REASONS = {
    "5": "Congé",
    "6": "Excusé",
    "8": "Préside la séance",
    "9": "Membre du Gouvernement",
    "10": "Élu à l'Assemblée nationale",
    "11": "Élu au Parlement européen",
    "12": "Déport",
}
_STATUSES = {
    "01": Text.Status.PENDING,
    "02": Text.Status.LAPSED,  # Joined to another one.
    "03": Text.Status.REJECTED,
    "05": Text.Status.LAPSED,
    "06": Text.Status.WITHDRAWN,
}
_BODIES = {"A": "Assemblée nationale", "S": "Sénat"}
#: What happens to a text, from the order that the source gives to its versions. The versions that
#: are neither adopted nor rejected are in the second list.
_INTRODUCED, _DECISION, _COMMITTEE = "0", "1", "2"
_OTHER_VERSIONS = {
    "10": TextStep.Kind.OTHER,  # No longer on the agenda
    "13": TextStep.Kind.COMMITTEE,  # Sent back to it
    "15": TextStep.Kind.WITHDRAWN,
    "24": TextStep.Kind.WITHDRAWN,
    "37": TextStep.Kind.OTHER,  # No vote in time, for a budget
    "47": TextStep.Kind.OTHER,
}
#: A text of a law, and not a motion against it.
_LAW = "1"
#: The summaries start with their length, and often with a link to an article.
_BEFORE_SUMMARY = re.compile(r"^\d+\s+|Lire le billet de l.Espace presse\s*")
#: A part of the Senate is elected every three years. The election of 2007 was held in 2008.
_FIRST_RENEWAL, _RENEWALS_FROM = 2004, 2008
#: Those who have no group, or not yet.
_NO_GROUP = {"AUCUN"}
#: The names of the groups, as the pages and the titles of the ballots write them. The files only
#: give the name of today, even for the votes of twenty years ago. Each is dated from the renewal,
#: or else from the first ballot where it appears. A group that is not here keeps the name of the
#: files.
_NAMES = {
    "CRC": (
        (date(2004, 10, 1), "Groupe communiste républicain et citoyen"),
        (
            date(2008, 12, 4),
            "Groupe communiste, républicain, citoyen et des sénateurs du parti de gauche",
        ),
        (date(2011, 10, 1), "Groupe communiste républicain et citoyen"),
        (date(2017, 10, 2), "Groupe communiste républicain citoyen et écologiste"),
        (date(2023, 10, 2), "Groupe Communiste Républicain Citoyen et Écologiste - Kanaky"),
    ),
    "LREM": (
        (date(2017, 6, 28), "Groupe La République En Marche"),
        (
            date(2020, 10, 1),
            "Groupe Rassemblement des démocrates, progressistes et indépendants",
        ),
    ),
    "NI": ((date(2004, 10, 1), "Sénateurs ne figurant sur la liste d'aucun groupe"),),
    "RDSE": ((date(2004, 10, 1), "Groupe du Rassemblement Démocratique et Social Européen"),),
    "SOC": (
        (date(2004, 10, 1), "Groupe socialiste"),
        (
            date(2011, 10, 1),
            "Groupe Socialiste, Apparentés et Groupe Europe Écologie Les Verts rattaché",
        ),
        (date(2012, 1, 12), "Groupe socialiste et apparentés"),
        (date(2015, 6, 16), "Groupe socialiste et républicain"),
        (date(2020, 10, 1), "Groupe Socialiste, Écologiste et Républicain"),
    ),
    "UC": (
        (date(2004, 10, 1), "Groupe Union centriste"),
        (date(2011, 10, 1), "Groupe de l'Union Centriste et Républicaine"),
        (date(2012, 10, 23), "Groupe Union des Démocrates et Indépendants - UC"),
        (date(2017, 7, 11), "Groupe Union Centriste"),
        (date(2026, 10, 1), "Groupe Union Centriste et Indépendants"),
    ),
    "UMP": (
        (date(2004, 10, 1), "Groupe Union pour un Mouvement Populaire"),
        (date(2015, 6, 3), "Groupe Les Républicains"),
    ),
}
#: The archive of the reports of the sittings, and the names of the files in it.
REPORTS = "debats/cri.zip"
_REPORT = re.compile(r"cri/d(\d{4})(\d\d)(\d\d)\.xml")
#: Those who only sat before have neither vote nor speech.
_FIRST_REPORT = date(2003, 1, 1)
_ESCAPED = re.compile(r"\\(.)")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


class SenatProvider(DataProvider):
    """The groups, texts, sittings and ballots of the Senate, all in the same files."""

    name = "senat"
    display_name = "Sénat"
    site_url = "https://data.senat.fr/"
    documentation_url = "https://data.senat.fr/dosleg/"
    publisher = "Sénat"
    license = "Licence Ouverte"
    license_url = "https://data.senat.fr/licence/"
    dataset_url = "https://data.senat.fr/data"
    citation = "Sénat, données ouvertes"

    def fetch(self, dataset, path):
        urls = {name: f"{dataset.url}/{file}" for name, file in _FILES.items()}
        # Only the list of the reports: the archive is very large.
        with zipfile.ZipFile(io.BufferedReader(RemoteFile(f"{dataset.url}/{REPORTS}"))) as archive:
            reports = "\n".join(sorted(filter(report_day, archive.namelist())))
        return download_all(urls, path, texts={"reports": reports})

    def read(self, path):
        with zipfile.ZipFile(path) as files:
            memberships = _read_memberships(files.read("groups").decode("cp1252"))
            days = {
                day[:10]: congress != "O"
                for day, congress in _read_tables(files, "debates")["debats"]
            }
            reports = {report_day(name) for name in files.read("reports").decode().split()}
            tables = _read_tables(files, "texts")
        renewals = _Renewals()
        votes = defaultdict(list)
        for session, number, *vote in tables["votsen"]:
            votes[session, number].append(vote)
        groups = _Groups(memberships, renewals)

        yield from renewals.facts()
        yield from groups.facts()
        for code, member in memberships.items():
            if any(end is None or end >= _FIRST_REPORT for _, end, _, _ in member["groups"]):
                yield PersonFact(scheme=CHAMBER, code=code, name=member["name"])
        texts, text_of = _read_texts(tables)
        yield from texts
        yield from _read_sittings(days, reports, tables["date_seance"], text_of, texts)
        ballots = {ballot[:2]: ballot for ballot in tables["scr"]}
        person, to_vote = cache(Person), cache(CastVote)
        for key in sorted(ballots.keys() | votes.keys(), key=lambda key: tuple(map(int, key))):
            code = "-".join(key)
            if key not in ballots:
                yield Rejection(f"ballot/{code}", "The source gives its votes, but not its result.")
                continue
            try:
                yield _read_ballot(
                    code, ballots[key], votes[key], renewals, groups, text_of, person, to_vote
                )
            except (KeyError, ValueError) as error:
                yield Rejection(f"ballot/{code}", f"Unreadable: {error!r}")


class _Renewals:
    """The periods between two elections of a part of the Senate."""

    def __init__(self):
        today = date.today()
        years = [_FIRST_RENEWAL, *range(_RENEWALS_FROM, today.year + 1, 3)]
        self.starts = [day for day in map(_opening, years) if day <= today]

    def at(self, day):
        """The first day of the period of ``day``."""
        return max(start for start in self.starts if start <= day)

    def end(self, start):
        """The last day of the period that starts on ``start``, or None if it is not over."""
        return min(
            (later - timedelta(days=1) for later in self.starts if later > start), default=None
        )

    def facts(self):
        for start in self.starts:
            yield LegislatureFact(
                chamber=CHAMBER,
                code=str(start.year),
                name=f"Sénat issu du renouvellement de {start.year}",
                starts_on=start,
                ends_on=self.end(start),
            )


def _opening(year):
    """The session, and the terms, start on the first day of October that is not a Sunday."""
    day = date(year, 10, 1)
    return day + timedelta(days=day.weekday() == 6)


class _Groups:
    """The groups of each period, and that of each senator on each day.

    The source gives each group the name that it has today: see ``_NAMES``.
    """

    def __init__(self, memberships, renewals):
        self.memberships, self.renewals = memberships, renewals
        self.of = cache(self._of)

    def _of(self, senator, day):
        """The code of the group of ``senator`` on ``day``, or an empty text."""
        for start, end, group, _ in self.memberships.get(senator, {}).get("groups", ()):
            if start <= day and (end is None or day <= end) and group not in _NO_GROUP:
                return self.code(group, day)
        return ""

    def code(self, group, day):
        """A group that takes another name is another one."""
        since = max((start for start, *_ in _NAMES.get(group, ()) if start <= day), default=None)
        renewal = self.renewals.at(day)
        code = f"{renewal.year}-{group}"
        return f"{code}-{since:%Y%m%d}" if since and since > renewal else code

    def facts(self):
        found = {}
        for member in self.memberships.values():
            for start, end, group, name in member["groups"]:
                if group in _NO_GROUP:
                    continue
                names = _NAMES.get(group) or [(date.min, name)]
                for position, (since, name) in enumerate(names):
                    later = names[position + 1 :]
                    until = later[0][0] - timedelta(days=1) if later else date.max
                    for renewal in self.renewals.starts:
                        first = max(start, since, renewal)
                        last = min(
                            end or date.max,
                            until,
                            self.renewals.end(renewal) or date.max,
                        )
                        if first <= last:
                            days = found.setdefault((renewal, self.code(group, first), name), [])
                            days.append((first, last))
        for (renewal, code, name), days in sorted(found.items()):
            last = max(last for _, last in days)
            yield GroupFact(
                chamber=CHAMBER,
                legislature=str(renewal.year),
                code=code,
                name=name,
                starts_on=min(first for first, _ in days),
                ends_on=None if last == date.max else last,
            )


def _read_memberships(content):
    """The name and the groups of each senator. A line per function in the group: they repeat."""
    lines = (line for line in content.splitlines() if not line.startswith("%"))
    people = {}
    for row in csv.DictReader(lines):
        member = people.setdefault(
            row["Matricule"], {"name": f"{row['Prénom']} {row['Nom']}", "groups": []}
        )
        group = (
            _day(row["Date de début d'appartenance"]) or date.min,
            _day(row["Date de fin d'appartenance"]),
            row["Code du groupe politique"],
            row["Nom court du groupe politique"],
        )
        if group not in member["groups"]:
            member["groups"].append(group)
    return people


def _read_tables(files, name):
    """The rows of the tables of ``_TABLES`` in a PostgreSQL text dump, which nothing runs."""
    wanted = _TABLES[name]
    tables = {table: [] for table in wanted}
    with zipfile.ZipFile(io.BytesIO(files.read(name))) as archive:
        [member] = [member for member in archive.namelist() if member.endswith(".sql")]
        with archive.open(member) as dump:
            rows, places = None, ()
            for line in io.TextIOWrapper(dump, encoding="utf-8", errors="replace", newline="\n"):
                if rows is None:
                    if line.startswith("COPY "):
                        table, columns = re.match(r"COPY (\S+) \((.*)\) FROM", line).groups()
                        if table in wanted:
                            columns = columns.split(", ")
                            places = [columns.index(column) for column in wanted[table]]
                            rows = tables[table]
                elif line.startswith("\\."):
                    rows = None
                else:
                    values = line.rstrip("\n").split("\t")
                    rows.append(tuple(_value(values[place]) for place in places))
    return tables


def _value(text):
    if text == "\\N":
        return ""
    if "\\" in text:
        text = _ESCAPED.sub(lambda found: _ESCAPES.get(found[1], found[1]), text)
    return text.strip()


def _restore(text):
    """Some quotes and dashes were written in Windows-1252, and read as something else."""
    return re.sub(
        r"[\x80-\x9f]", lambda found: found[0].encode("latin-1").decode("cp1252", "ignore"), text
    )


def _clean(text):
    return " ".join(_restore(text).split())


def _title(text):
    text = _clean(text)
    return text[:1].upper() + text[1:]


def _day(text):
    return date.fromisoformat(text[:10]) if text else None


def _read_texts(tables):
    """All the texts, by code, and that of each entry of the agenda."""
    text_of_reading = {reading: text for reading, text, _, _ in tables["lecture"]}
    text_of_step = {step: text_of_reading.get(reading) for step, reading, _ in tables["lecass"]}
    text_of = {entry: text_of_step.get(step) for entry, step, _ in tables["date_seance"]}
    kinds = {code: (name, gender) for code, name, gender in tables["typloi"]}
    versions = _read_versions(tables, text_of_reading)
    opinions = dict(tables["deccoc"])
    texts = []
    for code, kind, page, title, detail, *life in tables["loi"]:
        name, gender = kinds.get(kind, ("", ""))
        found = versions.get(code, ())
        texts.append(
            _read_text(
                life,
                [read(gender == "F") for _, read, _ in found],
                opinions,
                chamber=CHAMBER,
                code=code,
                title=_title(f"{title} {detail}"),
                kind=_title(name),
                url=f"{_SITE}/dossier-legislatif/{page}.html" if page else "",
                document_url=next((url for _, _, url in reversed(found) if url), ""),
            )
        )
    known = {text.code for text in texts}
    return texts, {entry: text for entry, text in text_of.items() if text in known}


def _read_versions(tables, text_of_reading):
    """The versions of each text in their order: a key to sort them, a way to read each, its page.

    Each one comes from a step: the introduction, the report of a committee or a decision.
    """
    order_of_stage = dict(tables["typlec"])
    stages = {
        reading: (int(order_of_stage.get(kind) or 0), _title(name))
        for reading, _, kind, name in tables["lecture"]
    }
    steps = {step: (reading, int(order or 0)) for step, reading, order in tables["lecass"]}
    origins = {code: about for code, *about in tables["oritxt"]}
    found = defaultdict(list)
    for origin, kind, place, step, page, day in tables["texte"]:
        if kind != _LAW or origin not in origins or step not in steps or not day:
            continue
        reading, chamber = steps[step]
        rank, stage = stages[reading]
        phase = origins[origin][1]
        url = {"I": f"{_SITE}/leg/{page}", "E": _secure(page)}.get(place, "") if page else ""
        url = url.rstrip("#")
        # A decision comes after the committee, in spite of the number of its phase.
        moment = (_day(day), rank, chamber, (_INTRODUCED, _COMMITTEE, _DECISION).index(phase))
        read = partial(_read_version, origin, origins[origin], _day(day), stage, url)
        found[text_of_reading[reading]].append((moment, read, url))
    for versions in found.values():
        versions.sort(key=lambda version: version[0])
    return found


def _read_version(origin, about, day, stage, url, feminine):
    name, phase, chamber, feminine_name, adopted = about
    kind = {_INTRODUCED: TextStep.Kind.INTRODUCED, _COMMITTEE: TextStep.Kind.COMMITTEE}.get(phase)
    kind = _OTHER_VERSIONS.get(origin) or kind
    if kind is None:
        kind = TextStep.Kind.REJECTED if adopted == "N" else TextStep.Kind.ADOPTED
    joint = "Commission mixte paritaire"
    title = "Texte de la commission" if name.startswith("de la commission") else ""
    return Step(
        day,
        title or _title(feminine_name if feminine else name),
        kind,
        joint if stage.startswith(joint) and phase == _COMMITTEE else _BODIES.get(chamber, ""),
        stage,
        url=url,
    )


def _read_text(life, steps, opinions, **values):
    (
        status, number, summary, signed, published, journal,
        hurried, asked, asked_by, judged, opinion, judgment,
    ) = life  # fmt: skip
    review, court = TextStep.Kind.REVIEW, "Conseil constitutionnel"
    if hurried:
        steps.append(Step(_day(hurried), "Procédure accélérée engagée"))
    if asked:
        steps.append(Step(_day(asked), "Saisine", review, court, detail=_title(asked_by)))
    if judged:
        opinion = _title(opinions.get(opinion, ""))
        steps.append(
            Step(_day(judged), "Décision", review, court, detail=opinion, url=_secure(judgment))
        )
    if signed:
        steps.append(french_laws.sign(_day(signed), number))
        if published:
            steps.append(french_laws.publish(_day(published), _secure(journal)))
    # The same code is for the laws and for the resolutions.
    done = Text.Status.ENACTED if signed else Text.Status.ADOPTED
    return TextFact(
        opened_on=min((step.happened_on for step in steps), default=None),
        status=done if signed or status == "04" else _STATUSES.get(status, ""),
        law_number=number,
        summary=_read_summary(summary),
        steps=tuple(sorted(steps, key=lambda step: step.happened_on)),
        **values,
    )


def _read_summary(text):
    return _BEFORE_SUMMARY.sub("", to_text(_restore(text))).strip()


def _secure(url):
    return re.sub("^http:", "https:", url)


def report_day(name):
    """The day of a report, such as "2026-12-17", or None for another file of their archive."""
    found = _REPORT.fullmatch(name)
    return "-".join(found.groups()) if found else None


def _read_sittings(days, reports, entries, text_of, texts):
    """One per day: the source does not tell the sittings of a day apart, nor their hours.

    ``days`` tells those that were held, and whether it was in the Senate, but a month late. The
    last reports are only trusted for a day that is on the agenda: one had a wrong date.
    """
    titles = {text.code: text.title for text in texts}
    agenda = defaultdict(list)
    for entry, _, day in sorted(entries, key=lambda entry: int(entry[0])):
        if day and entry in text_of and text_of[entry] not in agenda[day[:10]]:
            agenda[day[:10]].append(text_of[entry])
    held = {day for day, here in days.items() if here} | (reports & agenda.keys())
    for day in sorted(held | agenda.keys()):
        month, page = day[:7].replace("-", ""), day.replace("-", "")
        yield SittingFact(
            chamber=CHAMBER,
            code=day,
            title="Séance publique",
            starts_at=datetime.fromisoformat(f"{day}T12:00").replace(tzinfo=_TIMEZONE),
            time_known=False,
            status=Sitting.Status.CONFIRMED if day in held else Sitting.Status.PLANNED,
            url=f"{_SITE}/seances/s{month}/s{page}/st{page}000.html" if day in held else "",
            agenda=tuple(Item(titles[text], text) for text in agenda.get(day, ())),
        )


def _read_ballot(code, ballot, cast, renewals, groups, text_of, person, to_vote):
    session, number, entry, title, day, in_favour, against, voters, counted, needed = ballot
    in_favour, against, needed = int(in_favour), int(against), int(needed or 0)
    held_on = _day(day)
    tallies, votes = defaultdict(Counter), []
    for senator, position, status in sorted(cast):
        group, position = groups.of(senator, held_on), _POSITIONS[position]
        tallies[group][position] += 1
        votes.append(
            to_vote(
                person=person(CHAMBER, senator),
                position=position,
                group=group,
                reason=_REASONS.get(status, "") if position == Position.NOT_VOTING else "",
            )
        )
    adopted = in_favour > against and in_favour >= needed
    return BallotFact(
        chamber=CHAMBER,
        legislature=str(renewals.at(held_on).year),
        code=code,
        number=int(number),
        held_on=held_on,
        title=_title(title),
        outcome=Ballot.Outcome.ADOPTED if adopted else Ballot.Outcome.REJECTED,
        detail=Ballot.Detail.FULL if votes else Ballot.Detail.NONE,
        sitting=day[:10],
        text=text_of.get(entry, ""),
        votes_for=in_favour,
        votes_against=against,
        abstentions=int(voters) - int(counted),
        required=needed or None,
        url=f"{_SITE}/scrutin-public/{session}/scr{session}-{number}.html",
        groups=tuple(_count(group, tally) for group, tally in sorted(tallies.items()) if group),
        votes=tuple(votes),
    )


def _count(group, tally):
    """What the page of the ballot says of a group, counted again from the votes."""
    cast = Counter({position: tally[position] for position in tally if tally[position]})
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
