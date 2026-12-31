"""The votes and the sittings of the Sejm, the lower house of the Parliament of Poland.

The number of a member is that of their card for one term: in the next one it is someone else's.
"""

import json
import os
import re
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

from data_bridge import DataProvider, DownloadError, Rejection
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
)
from django_parliament.models import Ballot, Position, Sitting

from .files import download_all
from .html_text import to_text

CHAMBER = "pl-sejm"
#: Who asks, and how to reach them: the terms of use require both.
CONTACT = "DATA_BRIDGE_SEJM_USER_AGENT"
_API = "https://api.sejm.gov.pl/sejm"
_TIMEZONE = ZoneInfo("Europe/Warsaw")
#: No more than 60 requests a minute, by the terms of use.
_PAUSE = 1
#: So many votes are asked again each time, for the corrections of the first days.
_LATEST = 20
_TERMS = {10: (date(2023, 11, 13), None)}
_DAYS, _SITTINGS, _CLUBS, _READ_ON = "votings", "proceedings", "clubs", "read-on"
_POSITIONS = {
    "YES": Position.FOR,
    "NO": Position.AGAINST,
    "ABSTAIN": Position.ABSTENTION,
    "ABSENT": Position.NOT_VOTING,
}
_POINT = re.compile(r"^Pkt\.? *\d+\.? *(porz\. dzien\. *)?", re.IGNORECASE)
_ENTRY = re.compile(r"<li[^>]*>(.*?)</li>", re.DOTALL)


class SejmProvider(DataProvider):
    """A file for each vote, with everyone's choice and club that day."""

    name = "sejm"
    display_name = "Sejm"
    publisher = "Kancelaria Sejmu"
    #: The documentation names none.
    license = "Aucune licence nommée ; citer la source"
    site_url = "https://www.sejm.gov.pl/"
    documentation_url = "https://api.sejm.gov.pl/sejm.html"
    dataset_url = _API
    required_settings = (CONTACT,)

    def __init__(self, term):
        self.term = term
        self.starts_on, self.ends_on = _TERMS[term]
        super().__init__(name=f"sejm_{term}", display_name=f"Sejm, {term}e législature")
        self.dataset_version = str(term)
        self.citation = f"Kancelaria Sejmu, Sejm API, kadencja {term}"

    def fetch(self, dataset, path, former=None):
        """``former`` is the archive of the last time: only what may have changed is asked again."""
        agent = os.environ.get(CONTACT, "").strip()
        if not agent:
            raise DownloadError(
                f"The Sejm wants to know who asks. Set {CONTACT}, such as "
                '"MyApplication/1.0 (https://example.org; admin@example.org)". '
                f"See {self.documentation_url}"
            )
        root = f"{_API}/term{self.term}"
        lists = {name: f"{root}/{name}" for name in (_DAYS, _SITTINGS, _CLUBS)}
        with tempfile.TemporaryDirectory() as folder:
            index = Path(folder) / "index"
            download_all(lists, index, pause=_PAUSE, user_agent=agent)
            with zipfile.ZipFile(index) as files:
                texts = {name: files.read(name) for name in lists}
        try:
            days = json.loads(texts[_DAYS])
            counts = Counter()
            for day in days:
                counts[day["proceeding"]] += day["votingsNum"]
        except (KeyError, TypeError, ValueError) as error:
            raise DownloadError(f"{lists[_DAYS]}: not the expected list.") from error
        urls = {
            f"{sitting}-{number}": f"{root}/votings/{sitting}/{number}"
            for sitting, count in sorted(counts.items())
            for number in range(1, count + 1)
        }
        return download_all(
            urls,
            path,
            compress=True,
            texts=texts | {_READ_ON: date.today().isoformat()},
            pause=_PAUSE,
            former=former,
            fresh=list(urls)[-_LATEST:],
            user_agent=agent,
        )

    def read(self, path):
        yield LegislatureFact(
            chamber=CHAMBER,
            code=str(self.term),
            name=f"{self.term}e législature",
            starts_on=self.starts_on,
            ends_on=self.ends_on,
        )
        self.person, self.to_vote = cache(Person), cache(CastVote)
        self.people, self.clubs, ballots = {}, set(), []
        with zipfile.ZipFile(path) as files:
            names = {club["id"]: club["name"] for club in json.loads(files.read(_CLUBS))}
            sittings = json.loads(files.read(_SITTINGS))
            today = files.read(_READ_ON).decode()
            for name in files.namelist():
                if name in (_DAYS, _SITTINGS, _CLUBS, _READ_ON):
                    continue
                try:
                    ballot = self._read_vote(name, json.loads(files.read(name)))
                except (KeyError, TypeError, ValueError) as error:
                    yield Rejection(f"ballot/{name}", f"Unreadable: {error!r}")
                    continue
                if ballot:
                    ballots.append(ballot)
        for code, name in sorted(self.people.items()):
            yield PersonFact(scheme=CHAMBER, code=code, name=name)
        for club in sorted(self.clubs):
            yield GroupFact(
                chamber=CHAMBER,
                legislature=str(self.term),
                code=self._name_group(club),
                name=names.get(club, club),
                short_name=club[:50],
            )
        yield from _read_sittings(sittings, today)
        yield from ballots

    def _name_group(self, club):
        return f"{self.term}-{club}"

    def _read_vote(self, code, vote):
        in_favour, against, abstentions = vote["yes"], vote["no"], vote["abstain"]
        # A choice between names is not for or against, and a count of those present neither.
        if vote["kind"] == "ON_LIST" or not in_favour + against + abstentions:
            return None
        tallies, votes = defaultdict(Counter), []
        for member in vote.get("votes") or ():
            position = _POSITIONS[member["vote"]]
            person = f"{self.term}-{member['MP']}"
            club = member.get("club") or ""
            group = self._name_group(club) if club else ""
            self.people[person] = f"{member['firstName']} {member['lastName']}"
            if club:
                self.clubs.add(club)
                tallies[group][position] += 1
            votes.append(
                self.to_vote(person=self.person(CHAMBER, person), position=position, group=group)
            )
        needed = vote["majorityVotes"]
        day = vote["date"][:10]
        about = (_POINT.sub("", vote["title"]), vote.get("topic") or vote.get("description"))
        links = {link["rel"]: link["href"] for link in vote.get("links") or ()}
        return BallotFact(
            chamber=CHAMBER,
            legislature=str(self.term),
            code=f"{self.term}-{code}",
            number=vote["votingNumber"],
            held_on=date.fromisoformat(day),
            title=" · ".join(" ".join(text.split()).rstrip(".") for text in about if text),
            kind="Majorité absolue" if vote["majorityType"] == "ABSOLUTE_MAJORITY" else "",
            outcome=Ballot.Outcome.ADOPTED if in_favour >= needed else Ballot.Outcome.REJECTED,
            detail=Ballot.Detail.FULL if votes else Ballot.Detail.NONE,
            sitting=day,
            votes_for=in_favour,
            votes_against=against,
            abstentions=abstentions,
            required=needed,
            url=links.get("pdf", ""),
            groups=tuple(_count(group, tally) for group, tally in sorted(tallies.items())),
            votes=tuple(sorted(votes, key=lambda one: one.person.code)),
        )


def _count(group, tally):
    ranked = Counter(
        {position: count for position, count in tally.items() if position != Position.NOT_VOTING}
    ).most_common(2)
    clear = ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1])
    return GroupCount(
        group=group,
        position=ranked[0][0] if clear else "",
        members=sum(tally.values()),
        votes_for=tally[Position.FOR],
        votes_against=tally[Position.AGAINST],
        abstentions=tally[Position.ABSTENTION],
    )


def _read_sittings(sittings, today):
    """One per day. The agenda is that of all the days of a sitting, and has no hours."""
    days = {}
    for sitting in sittings:
        entries = (to_text(entry) for entry in _ENTRY.findall(sitting.get("agenda") or ""))
        agenda = tuple(Item(title) for title in dict.fromkeys(map(_join, entries)) if title)
        for day in sitting["dates"]:
            # A joint session with the Senate has no number, and can fall on the same day.
            if day not in days or sitting["number"]:
                days[day] = SittingFact(
                    chamber=CHAMBER,
                    code=day,
                    title=_name_sitting(sitting["number"]),
                    starts_at=datetime.fromisoformat(f"{day}T12:00").replace(tzinfo=_TIMEZONE),
                    time_known=False,
                    status=(Sitting.Status.CONFIRMED if day < today else Sitting.Status.PLANNED),
                    agenda=agenda,
                )
    for _, sitting in sorted(days.items()):
        yield sitting


def _name_sitting(number):
    if not number:
        return "Séance publique"
    return "1re séance" if number == 1 else f"{number}e séance"


def _join(text):
    return " ".join(text.split())
