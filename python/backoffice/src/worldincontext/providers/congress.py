"""The roll-call votes of the Congress of the United States, a file for each vote.

The House of Representatives and the Senate each publish theirs, in their own format. Members
have an identifier in both, but not the same one.
"""

import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from functools import cache

from data_bridge import DataProvider, DownloadError, Rejection
from defusedxml import ElementTree
from django_data_bridge.engine import latest_file
from django_parliament.loading import (
    BallotFact,
    CastVote,
    GroupCount,
    GroupFact,
    LegislatureFact,
    Person,
    PersonFact,
)
from django_parliament.models import Ballot, Position
from providerkit import Fallback

from . import us_senate_copies
from .congress_bills import HOUSE, SENATE, find_text
from .files import download_all, download_text
from .former import opened

#: So many votes are asked again each time: both chambers correct some of them in the next days.
_LATEST = 20
_POSITIONS = {
    "yea": Position.FOR,
    "aye": Position.FOR,
    "guilty": Position.FOR,
    "nay": Position.AGAINST,
    "no": Position.AGAINST,
    "not guilty": Position.AGAINST,
    "present": Position.ABSTENTION,
    "present, giving live pair": Position.ABSTENTION,
    "not voting": Position.NOT_VOTING,
}
_PARTIES = {"R": "Republican", "D": "Democratic", "I": "Independent", "L": "Libertarian"}
#: Said of the votes that need more than half: their result would be hard to understand.
_MAJORITIES = {"2/3": "Majorité des deux tiers", "3/5": "Majorité des trois cinquièmes"}
#: The questions of the Senate whose title is only the number of a text.
_ON_TEXT = re.compile(r"On (Passage|the (Joint |Concurrent )?Resolution)")
_NO_PURPOSE = "No Statement of Purpose on File."
#: How the results end, the most precise first: "Amendment Not Agreed to".
_RESULTS = (
    (r"not (agreed to|sustained|well taken|guilty|confirmed|passed)", Ballot.Outcome.REJECTED),
    (r"failed|rejected|veto sustained|defeated", Ballot.Outcome.REJECTED),
    (r"passed|agreed to|confirmed|sustained|well taken|overridden|guilty", Ballot.Outcome.ADOPTED),
)


class _CongressProvider(DataProvider):
    """The votes of one chamber over one Congress, which lasts two years."""

    publisher: str
    chamber: str
    #: Who gives the identifiers of the members.
    scheme: str
    #: Seconds between two files.
    pause: float
    #: Works of the United States government are in the public domain.
    license = "Domaine public"
    license_url = "https://www.usa.gov/government-copyright"

    def __init__(self, congress):
        self.congress = congress
        self.year = 1787 + 2 * congress
        self.ordinal = f"{congress}{_get_suffix(congress)} Congress"
        super().__init__(
            name=f"{self.chamber.replace('-', '_')}_{congress}",
            display_name=f"{self.publisher}, {self.ordinal}",
        )
        self.dataset_version = str(congress)
        self.citation = f"{self.publisher}, roll call votes, {self.ordinal}"

    def fetch(self, dataset, path, former=None):
        """``former`` is the archive of the last time: only what may have changed is asked again."""
        urls, fresh = dict(self.references), list(self.references)
        for session in (1, 2):
            today, year = date.today(), self.year + session - 1
            if today < date(year, 1, 3):
                break
            try:
                votes = self._list(session, year)
            except (DownloadError, ElementTree.ParseError):
                if today > date(year, 1, 31):
                    raise
                votes = {}  # The list only exists after the first vote of the year.
            urls |= votes
            fresh += list(votes)[-_LATEST:]
        return download_all(urls, path, compress=True, pause=self.pause, former=former, fresh=fresh)

    def read(self, path):
        yield LegislatureFact(
            chamber=self.chamber,
            code=str(self.congress),
            name=self.ordinal,
            starts_on=date(self.year, 1, 3),
            ends_on=date(self.year + 2, 1, 2),
        )
        people, groups, ballots = {}, {}, []
        self.person, self.to_vote = cache(Person), cache(CastVote)
        with zipfile.ZipFile(path) as files:
            for name in files.namelist():
                if name in self.references:
                    continue
                try:
                    vote = ElementTree.fromstring(files.read(name))
                    ballot = self._read_vote(name, vote, people, groups)
                except (ElementTree.ParseError, AttributeError, KeyError, ValueError) as error:
                    yield Rejection(f"ballot/{name}", f"Unreadable: {error!r}")
                    continue
                if ballot:
                    ballots.append(ballot)
            people |= {
                code: name for code, name in self._read_names(files).items() if code in people
            }
        for code, name in sorted(people.items()):
            yield PersonFact(scheme=self.scheme, code=code, name=name)
        yield from groups.values()
        yield from ballots

    def _build(self, code, cast, people, groups, about, **values):
        """The fact of a vote, from the identifier, name, party and choice of each member.

        ``about`` is the name of a text, or something else.
        """
        tallies, votes = defaultdict(Counter), {}
        for member, name, party, choice in cast:
            position = _POSITIONS[choice.strip().lower()]
            group = f"{self.congress}-{party}"
            groups.setdefault(
                group,
                GroupFact(
                    chamber=self.chamber,
                    legislature=str(self.congress),
                    code=group,
                    name=_PARTIES[party],
                    short_name=party,
                ),
            )
            tallies[group][position] += 1
            people[member] = name
            votes[member] = self.to_vote(
                person=self.person(self.scheme, member), position=position, group=group
            )
        text_chamber, text = find_text(self.congress, about)
        return BallotFact(
            chamber=self.chamber,
            text_chamber=text_chamber,
            text=text,
            legislature=str(self.congress),
            code=code,
            detail=Ballot.Detail.FULL,
            groups=tuple(_count(group, tally) for group, tally in sorted(tallies.items())),
            votes=tuple(votes[member] for member in sorted(votes)),
            **values,
        )


class HouseProvider(_CongressProvider):
    name = "us_house"
    display_name = "House of Representatives"
    chamber = HOUSE
    scheme = "bioguide"
    pause = 0.25
    publisher = "Office of the Clerk, U.S. House of Representatives"
    site_url = "https://clerk.house.gov/Votes"
    documentation_url = "https://clerk.house.gov/Votes"
    dataset_url = "https://clerk.house.gov/Votes/MemberVotes"
    references = {"members": "https://clerk.house.gov/xml/lists/MemberData.xml"}

    def _list(self, session, year):
        """The votes of a year are numbered from 1. The page starts with the latest one."""
        ordinal = f"{session}{_get_suffix(session)}"
        page = download_text(
            f"{self.dataset_url}?CongressNum={self.congress}&Session={ordinal}&page=1",
            pause=self.pause,
        )
        numbers = [int(number) for number in re.findall(rf"/Votes/{year}(\d+)", page)]
        if not numbers:
            raise DownloadError(f"{self.dataset_url}: no vote is listed for {year}.")
        return {
            f"{year}-{number}": f"https://clerk.house.gov/evs/{year}/roll{number:03}.xml"
            for number in range(1, max(numbers) + 1)
        }

    def _read_names(self, files):
        """The votes only give the family name. Only the members of today have a full one."""
        members = ElementTree.fromstring(files.read("members")).iter("member-info")
        return {
            member.findtext("bioguideID"): member.findtext("official-name")
            for member in members
            if member.findtext("official-name")
        }

    def _read_vote(self, code, vote, people, groups):
        about = vote.find("vote-metadata")
        totals = about.find("vote-totals/totals-by-vote")
        # A roll call without a question, and the election of the Speaker, are not for or against.
        if about.findtext("vote-type") == "QUORUM" or totals is None:
            return None
        cast = []
        for item in vote.iter("recorded-vote"):
            member = item.find("legislator")
            name, state = re.sub(r"\s*\(.*\)", "", member.text), member.get("state")
            code_, party = member.attrib["name-id"], member.get("party")
            cast.append((code_, f"{name} ({state})", party, item.findtext("vote")))
        year, number = code.split("-")
        text, amendment = about.findtext("legis-num"), about.findtext("amendment-num")
        # One text has several votes on the same day: the question tells them apart.
        subject = [
            text,
            f"Amendment {amendment}" if amendment else "",
            about.findtext("vote-desc"),
            about.findtext("vote-question"),
        ]
        return self._build(
            code,
            cast,
            people,
            groups,
            text,
            number=int(number),
            held_on=datetime.strptime(about.findtext("action-date"), "%d-%b-%Y").date(),
            title=" · ".join(filter(None, subject)),
            kind=_MAJORITIES.get(about.findtext("vote-type").split()[0], ""),
            outcome=_read_result(about.findtext("vote-result")),
            votes_for=int(totals.findtext("yea-total")),
            votes_against=int(totals.findtext("nay-total")),
            abstentions=int(totals.findtext("present-total")),
            url=f"https://clerk.house.gov/Votes/{year}{number}",
        )


class SenateProvider(_CongressProvider):
    name = "us_senate"
    display_name = "Senate of the United States"
    chamber = SENATE
    scheme = "us-senate"
    #: Closer requests get refused, for a minute or so.
    pause = 1
    publisher = "U.S. Senate"
    site_url = "https://www.senate.gov/legislative/votes_new.htm"
    documentation_url = "https://www.senate.gov/legislative/votes_new.htm"
    dataset_url = "https://www.senate.gov/legislative/LIS/roll_call_lists"
    references: dict[str, str] = {}

    def find_fallback(self, service_name, dataset, path):
        with opened(latest_file(self)) as former:
            origin = us_senate_copies.YEAS_AND_NAYS
            day = us_senate_copies.copy_yeas_and_nays(self.congress, path, former, latest=_LATEST)
            if day is None:
                origin = us_senate_copies.VOTEVIEW
                day = us_senate_copies.copy_voteview(self.congress, path, former)
        return day and Fallback(path, origin=origin, day=day)

    def _list(self, session, year):
        edition = f"{self.congress}_{session}"
        menu = ElementTree.fromstring(
            download_text(f"{self.dataset_url}/vote_menu_{edition}.xml", pause=self.pause).encode()
        )
        numbers = sorted(int(item.text) for item in menu.iter("vote_number"))
        if not numbers:
            raise DownloadError(f"{self.dataset_url}: no vote is listed for {year}.")
        return {
            f"{self.congress}-{session}-{number}": f"{self._locate(session, number)}.xml"
            for number in numbers
        }

    def _locate(self, session, number):
        folder = "https://www.senate.gov/legislative/LIS/roll_call_votes"
        edition = f"{self.congress}{session}/vote_{self.congress}_{session}"
        return f"{folder}/vote{edition}_{number:05}"

    def _read_names(self, files):
        return {}

    def _read_vote(self, code, vote, people, groups):
        cast = [
            (
                member.findtext("lis_member_id"),
                f"{member.findtext('first_name')} {member.findtext('last_name')}",
                "I" if member.findtext("party").startswith("I") else member.findtext("party"),
                member.findtext("vote_cast"),
            )
            for member in vote.iterfind("members/member")
        ]
        _, session, number = code.split("-")
        title, question = vote.findtext("vote_title"), vote.findtext("question")
        detail = None
        if _ON_TEXT.match(question):
            detail = vote.findtext("vote_document_text")
        elif question.startswith("On the Amendment"):
            detail = vote.findtext("amendment/amendment_purpose")
        title = " · ".join(
            filter(None, (title or question, detail if detail != _NO_PURPOSE else ""))
        )
        day = " ".join(vote.findtext("vote_date").split(",")[:2])
        return self._build(
            code,
            cast,
            people,
            groups,
            vote.findtext("document/document_name")
            or vote.findtext("amendment/amendment_to_document_number"),
            number=int(number),
            held_on=datetime.strptime(" ".join(day.split()), "%B %d %Y").date(),
            title=" ".join(title.split()),
            kind=_MAJORITIES.get(vote.findtext("majority_requirement"), ""),
            outcome=_read_result(vote.findtext("vote_result")),
            votes_for=int(vote.findtext("count/yeas") or 0),
            votes_against=int(vote.findtext("count/nays") or 0),
            abstentions=int(vote.findtext("count/present") or 0),
            url=f"{self._locate(session, int(number))}.htm",
        )


def _get_suffix(number):
    if number % 100 in (11, 12, 13):
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")


def _read_result(text):
    for pattern, outcome in _RESULTS:
        if re.search(pattern, text or "", re.IGNORECASE):
            return outcome
    return Ballot.Outcome.UNKNOWN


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
