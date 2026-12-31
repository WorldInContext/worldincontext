"""The votes and the sittings of both houses of the Parliament of the United Kingdom.

Members keep the same identifier in both, even when they move from one to the other. Each vote
gives the party that everyone had that day.
"""

import html
import json
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from functools import cache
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

from .files import download_all, download_text

COMMONS, LORDS = "uk-commons", "uk-lords"
SCHEME = "uk-parliament"
_TIMEZONE = ZoneInfo("Europe/London")
_PAUSE = 0.2

#: First day of the first session and last day of the last one, from ``/calendar/sessions``. The
#: House of Lords does not change at an election: the same periods sort its votes.
_PARLIAMENTS = {
    52: (date(1997, 5, 7), date(2001, 5, 11)),
    53: (date(2001, 6, 13), date(2005, 4, 7)),
    54: (date(2005, 5, 11), date(2010, 4, 8)),
    55: (date(2010, 5, 18), date(2015, 3, 26)),
    56: (date(2015, 5, 18), date(2017, 4, 27)),
    57: (date(2017, 6, 21), date(2019, 12, 12)),
    58: (date(2019, 12, 19), date(2024, 5, 29)),
    59: (date(2024, 7, 9), None),
}
#: With fewer votes, nothing is decided. The quorum of the Commons is 40, with the four tellers
#: and the chair. That of the Lords depends on the question: its votes say so.
_LEAST_VOTES = 35
#: Votes needed to end a debate, by standing order 37 of the Commons.
_CLOSURE = 100
#: Two thirds of the 650 seats, by the act that applied from 2011 to 2022.
_EARLY_ELECTION = 434
_AMENDMENT = re.compile(r"\bmoved (?:manuscript )?amendments? (\d+\w*)", re.IGNORECASE)


class _ParliamentProvider(DataProvider):
    publisher = "UK Parliament"
    license = "Open Parliament Licence v3.0"
    license_url = (
        "https://www.parliament.uk/site-information/copyright-parliament/open-parliament-licence/"
    )
    chamber: str

    def __init__(self, parliament):
        self.parliament = parliament
        self.starts_on, self.ends_on = _PARLIAMENTS[parliament]
        self.ordinal = _get_ordinal(parliament)
        super().__init__(
            name=f"{self.name}_{parliament}",
            display_name=f"{self.display_name}, {self.ordinal} Parliament",
        )
        self.dataset_version = str(parliament)
        self.citation = f"{self.display_name}, {self.ordinal} Parliament"

    def _get_periods(self, last, months):
        """The first and last days of each group of ``months``, from the start until ``last``."""
        periods, start = [], self.starts_on
        while start <= last:
            month = (start.month - 1) // months * months + months
            following = date(start.year + month // 12, month % 12 + 1, 1)
            periods.append((start, min(following - timedelta(days=1), self.ends_on or last)))
            if self.ends_on and following > self.ends_on:
                break
            start = following
        return periods


class _VotesProvider(_ParliamentProvider):
    def read(self, path):
        yield LegislatureFact(
            chamber=self.chamber,
            code=str(self.parliament),
            name=f"{self.ordinal} Parliament",
            starts_on=self.starts_on,
            ends_on=self.ends_on,
        )
        self.people, self.groups = {}, {}
        self.person, self.to_vote = cache(Person), cache(CastVote)
        ballots = []
        with zipfile.ZipFile(path) as files:
            for name in files.namelist():
                try:
                    votes = json.loads(files.read(name))
                except ValueError as error:
                    yield Rejection(f"ballot/{name}", f"Unreadable: {error!r}")
                    continue
                for vote in votes if isinstance(votes, list) else [votes]:
                    # The two services do not write the same names in the same way.
                    vote = _lower(vote)
                    try:
                        ballots.append(self._read_vote(vote))
                    except (KeyError, TypeError, ValueError) as error:
                        code = vote.get("divisionid", name) if isinstance(vote, dict) else name
                        yield Rejection(f"ballot/{code}", f"Unreadable: {error!r}")
        for code, (_, name) in sorted(self.people.items()):
            yield PersonFact(scheme=SCHEME, code=code, name=name)
        yield from self.groups.values()
        yield from sorted(ballots, key=lambda ballot: int(ballot.code))

    def _build(self, vote, sides, **values):
        """The fact of a vote. ``sides`` are members, their position, and why if they have none."""
        day = date.fromisoformat(vote["date"][:10])
        tallies, votes = defaultdict(Counter), {}
        # Voting on both sides is how to abstain in person.
        both = set.intersection(
            *({member["memberid"] for member in members or ()} for members, *_ in sides[:2])
        )
        for members, position, reason in sides:
            for member in members or ():
                code = str(member["memberid"])
                if code in votes:
                    continue
                choice = Position.ABSTENTION if member["memberid"] in both else position
                # One member of the first years has no name in the source.
                name = member["name"] or f"Membre n° {code}, sans nom publié"
                self.people[code] = max(self.people.get(code, (day, "")), (day, name))
                group = self._get_group(member)
                tallies[group][choice] += 1
                votes[code] = self.to_vote(
                    person=self.person(SCHEME, code),
                    position=choice,
                    group=group,
                    by_proxy=bool(member.get("proxyname")),
                    reason=reason,
                )
        return BallotFact(
            chamber=self.chamber,
            legislature=str(self.parliament),
            code=str(vote["divisionid"]),
            number=vote["number"],
            held_on=day,
            sitting=day.isoformat(),
            detail=Ballot.Detail.FULL,
            groups=tuple(
                self._count(group, tally) for group, tally in sorted(tallies.items()) if group
            ),
            votes=tuple(votes[code] for code in sorted(votes)),
            **values,
        )

    def _get_group(self, member):
        party = member["party"]
        if not party:
            return ""
        code = f"{self.parliament}-{re.sub(r'[^a-z]+', '-', party.lower()).strip('-')}"
        color = f"#{member['partycolour'] or ''}".lower()
        self.groups.setdefault(
            code,
            GroupFact(
                chamber=self.chamber,
                legislature=str(self.parliament),
                code=code,
                name=party,
                short_name=member["partyabbreviation"] or "",
                color=color if re.fullmatch("#[0-9a-f]{6}", color) else "",
            ),
        )
        return code

    def _count(self, group, tally):
        in_favour, against = tally[Position.FOR], tally[Position.AGAINST]
        position = Position.FOR if in_favour > against else Position.AGAINST
        return GroupCount(
            group=group,
            position="" if in_favour == against else position,
            members=sum(tally.values()) if self.lists_everyone else None,
            votes_for=in_favour,
            votes_against=against,
            abstentions=tally[Position.ABSTENTION],
        )


class CommonsVotesProvider(_VotesProvider):
    """A file for each vote. Those who did not vote are listed too."""

    name = "uk_commons"
    display_name = "House of Commons, divisions"
    chamber = COMMONS
    site_url = "https://votes.parliament.uk/votes/commons"
    documentation_url = "https://commonsvotes-api.parliament.uk/swagger/ui/index"
    dataset_url = "https://commonsvotes-api.parliament.uk/data"
    lists_everyone = True
    #: How many votes the service lists at once, at most.
    _page = 25

    def fetch(self, dataset, path, former=None):
        """``former`` is the archive of the last time: only new and corrected votes are asked."""
        return download_all(self._list(), path, compress=True, pause=_PAUSE, former=former)

    def _list(self):
        """The name of a file changes when its vote is corrected."""
        urls, skip = {}, 0
        end = self.ends_on or date.today()
        while True:
            url = (
                f"{self.dataset_url}/divisions.json/search?queryParameters.startDate="
                f"{self.starts_on}&queryParameters.endDate={end}"
                f"&queryParameters.skip={skip}&queryParameters.take={self._page}"
            )
            votes = _read_list(url)
            for vote in votes:
                code = vote["DivisionId"]
                name = f"{code}-{re.sub(r'[^0-9]', '', vote['PublicationUpdated'] or '')}"
                urls[name] = f"{self.dataset_url}/division/{code}.json"
            if len(votes) < self._page:
                break
            skip += self._page
        if not urls:
            raise DownloadError(f"{self.dataset_url}: no vote is listed.")
        return dict(sorted(urls.items()))

    def _read_vote(self, vote):
        title = _clean(vote["friendlytitle"] or vote["title"])
        in_favour, against = vote["ayecount"], vote["nocount"]
        required = None
        if re.search("closure", title, re.IGNORECASE):
            required = _CLOSURE
        elif re.search("early parliamentary general election(?! bill)", title, re.IGNORECASE):
            required = _EARLY_ELECTION
        doubles = vote["doublemajorityayecount"], vote["doublemajoritynocount"]
        kinds = ["Vote différé"] if vote["isdeferred"] else []
        if None in doubles:
            outcome = _decide(in_favour, against, required)
        else:
            kinds.append("Double majorité")
            # That of all members, and that of those from the part of the country concerned.
            outcomes = {_decide(in_favour, against), _decide(*doubles)}
            outcome = (
                Ballot.Outcome.REJECTED
                if Ballot.Outcome.REJECTED in outcomes
                else min(outcomes, key=lambda one: one == Ballot.Outcome.ADOPTED)
            )
        if in_favour + against < _LEAST_VOTES:
            outcome = Ballot.Outcome.UNKNOWN
            kinds.append("Quorum non atteint")
        teller = "Compte les voix"
        return self._build(
            vote,
            (
                (vote["ayes"], Position.FOR, ""),
                (vote["noes"], Position.AGAINST, ""),
                (vote["ayetellers"], Position.NOT_VOTING, teller),
                (vote["notellers"], Position.NOT_VOTING, teller),
                (vote["novoterecorded"], Position.NOT_VOTING, ""),
            ),
            title=title,
            kind=", ".join(kinds),
            outcome=outcome,
            votes_for=in_favour,
            votes_against=against,
            required=required,
            url=f"https://votes.parliament.uk/votes/commons/division/{vote['divisionid']}",
        )


class LordsVotesProvider(_VotesProvider):
    """A file for each quarter. Those who did not vote are not listed."""

    name = "uk_lords"
    display_name = "House of Lords, divisions"
    chamber = LORDS
    site_url = "https://votes.parliament.uk/votes/lords"
    documentation_url = "https://lordsvotes-api.parliament.uk/index.html"
    dataset_url = "https://lordsvotes-api.parliament.uk/data/Divisions"
    lists_everyone = False

    def fetch(self, dataset, path, former=None):
        """Only the last two quarters are asked again: some votes are corrected."""
        urls = {
            f"{start}": f"{self.dataset_url}/search?StartDate={start}&EndDate={end}&take=1000"
            for start, end in self._get_periods(self.ends_on or date.today(), months=3)
        }
        return download_all(
            urls, path, compress=True, pause=_PAUSE, former=former, fresh=list(urls)[-2:]
        )

    def _read_vote(self, vote):
        in_favour, against = vote["authoritativecontentcount"], vote["authoritativenotcontentcount"]
        lost = vote["isinquorate"]
        found = _AMENDMENT.search(_clean(vote["amendmentmotionnotes"]))
        title = _clean(vote["title"])
        return self._build(
            vote,
            # The tellers are among them, and counted.
            (
                (vote["contents"], Position.FOR, ""),
                (vote["notcontents"], Position.AGAINST, ""),
            ),
            title=f"{title} · Amendment {found[1]}" if found else title,
            kind="Quorum non atteint" if lost else "",
            outcome=Ballot.Outcome.UNKNOWN if lost else _decide(in_favour, against),
            votes_for=in_favour,
            votes_against=against,
            url=f"https://votes.parliament.uk/votes/lords/division/{vote['divisionid']}",
        )


class SittingsProvider(_ParliamentProvider):
    """What each house does in its main chamber, a file for each month.

    The source gives the hour at which a sitting starts, but not the one at which it ended.
    """

    site_url = "https://whatson.parliament.uk/"
    documentation_url = "https://whatson-api.parliament.uk/"
    dataset_url = "https://whatson-api.parliament.uk/calendar/events/list.json"
    #: Not something that the house examines.
    _aside = frozenset({"Estimated rising time"})

    def __init__(self, chamber, parliament):
        self.chamber = chamber
        self.house = {COMMONS: "Commons", LORDS: "Lords"}[chamber]
        self.name = f"{chamber.replace('-', '_')}_sittings"
        self.display_name = f"House of {self.house}, calendar"
        super().__init__(parliament)

    def fetch(self, dataset, path, former=None):
        """What changes is asked again: the month before, this one, and those to come."""
        today = date.today()
        periods = self._get_periods(self.ends_on or today + timedelta(days=60), months=1)
        urls = {
            f"{start:%Y-%m}": f"{self.dataset_url}?queryParameters.house={self.house}"
            f"&queryParameters.startDate={start}&queryParameters.endDate={end}"
            for start, end in periods
        }
        recent = f"{today.replace(day=1) - timedelta(days=1):%Y-%m}"
        return download_all(
            urls,
            path,
            compress=True,
            texts={"read-on": today.isoformat()},
            pause=_PAUSE,
            former=former,
            fresh=[name for name in urls if name >= recent],
        )

    def read(self, path):
        days = defaultdict(list)
        with zipfile.ZipFile(path) as files:
            today = files.read("read-on").decode()
            for name in files.namelist():
                if name == "read-on":
                    continue
                try:
                    events = json.loads(files.read(name))
                    for event in events:
                        if event["Type"] == "Main Chamber" and not event["CancelledDate"]:
                            days[event["StartDate"][:10]].append(event)
                except (KeyError, TypeError, ValueError) as error:
                    yield Rejection(f"sitting/{name}", f"Unreadable: {error!r}")
        for day, events in sorted(days.items()):
            hours = [event["StartTime"] for event in events if event["StartTime"]]
            # Midnight is written for an unknown hour.
            hour = min((hour for hour in hours if hour != "00:00"), default="")
            past = day < today
            yield SittingFact(
                chamber=self.chamber,
                code=day,
                title="Séance publique",
                starts_at=datetime.fromisoformat(f"{day}T{hour or '12:00'}").replace(
                    tzinfo=_TIMEZONE
                ),
                time_known=bool(hour),
                status=Sitting.Status.CONFIRMED if past else Sitting.Status.PLANNED,
                url=f"https://hansard.parliament.uk/{self.house.lower()}/{day}" if past else "",
                agenda=tuple(
                    Item(title)
                    for title in dict.fromkeys(
                        " · ".join(
                            filter(None, map(_clean, (item["Category"], item["Description"])))
                        )
                        for item in events
                        if item["Category"] not in self._aside
                    )
                    if title
                ),
            )


def _read_list(url):
    text = download_text(url, pause=_PAUSE)
    try:
        return json.loads(text)
    except ValueError as error:
        raise DownloadError(f"{url}: not the expected list.") from error


def _lower(value):
    """The same content, with the names of its fields in lower case."""
    if isinstance(value, list):
        return [_lower(item) for item in value]
    if isinstance(value, dict):
        return {name.lower(): _lower(item) for name, item in value.items()}
    return value


def _clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())


def _decide(in_favour, against, required=None):
    """The source does not write the result. When both sides are equal, the chair or a rule
    decides, and the source does not say how."""
    if in_favour == against:
        return Ballot.Outcome.UNKNOWN
    adopted = in_favour > against and in_favour >= (required or 0)
    return Ballot.Outcome.ADOPTED if adopted else Ballot.Outcome.REJECTED


def _get_ordinal(number):
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"
