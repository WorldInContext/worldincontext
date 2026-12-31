"""The Parliament of the United Kingdom, with invented members and votes."""

import json
import re
from datetime import UTC, date, datetime

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_parliament.models import Ballot, Legislature, Sitting

from worldincontext.providers import files, uk_parliament

ANN, BOB, CLEO, DAN = (
    (1, "Ann Example", "Labour", "d50000"),
    (2, "Bob Sample", "Conservative", "0063ba"),
    (3, "Cleo Other", "Conservative", "0063ba"),
    (4, "Dan Teller", "Labour", "d50000"),
)


def commons_member(member, proxy=None):
    code, name, party, color = member
    return {
        "MemberId": code, "Name": name, "Party": party, "PartyColour": color,
        "PartyAbbreviation": party[:3], "ProxyName": proxy,
    }  # fmt: skip


def commons_vote(code, ayes=300, noes=200, **values):
    return {
        "DivisionId": code, "Date": "2024-10-08T19:05:00", "Number": code, "Title": "A bill",
        "PublicationUpdated": "2024-10-08T20:00:00", "FriendlyTitle": None, "IsDeferred": False,
        "AyeCount": ayes, "NoCount": noes, "DoubleMajorityAyeCount": None,
        "DoubleMajorityNoCount": None, "Ayes": [commons_member(ANN, "Someone")],
        "Noes": [commons_member(BOB)], "AyeTellers": [commons_member(DAN)], "NoTellers": None,
        "NoVoteRecorded": [commons_member(CLEO)], **values,
    }  # fmt: skip


def lords_member(member):
    code, name, party, color = member
    return {
        "memberId": code, "name": name, "party": party, "partyColour": color,
        "partyAbbreviation": party[:3],
    }  # fmt: skip


def lords_vote(code, contents=2, others=1, **values):
    return {
        "divisionId": code, "date": "2024-10-09T00:00:00", "number": 1, "title": "Water Bill",
        "amendmentMotionNotes": "<p>Lord Example moved amendment 12A, after &ldquo;x&rdquo;</p>",
        "authoritativeContentCount": contents, "authoritativeNotContentCount": others,
        "isInquorate": False, "contents": [lords_member(ANN), lords_member(DAN)],
        "notContents": [lords_member(BOB), dict.fromkeys(lords_member(BOB)) | {"memberId": 9}],
        **values,
    }  # fmt: skip


def event(day, hour, category, description, **values):
    return {
        "Type": "Main Chamber", "StartDate": f"{day}T00:00:00", "StartTime": hour,
        "Category": category, "Description": description, "CancelledDate": None, **values,
    }  # fmt: skip


class Today(date):
    @classmethod
    def today(cls):
        return cls(2024, 10, 20)


@pytest.fixture
def site(monkeypatch):
    """The votes of the Commons by code, those of the Lords, the events, and what was asked."""

    class Site:
        commons, lords, events, asked = {}, [], [], []

    site = Site()
    site.commons, site.lords, site.events, site.asked = {}, [], [], []

    def download(url, path, **options):
        site.asked.append(url)
        if found := re.search(r"/division/(\d+)\.json", url):
            content = site.commons[int(found[1])]
        elif "divisions.json/search" in url:
            skip = int(re.search(r"skip=(\d+)", url)[1])
            content = list(site.commons.values())[skip : skip + 25]
        elif "/Divisions/search" in url:
            start, end = re.search(r"StartDate=(\S+?)&EndDate=(\S+?)&", url).groups()
            content = [vote for vote in site.lords if start <= vote["date"][:10] <= end]
        else:
            start, end = re.search(r"startDate=(\S+?)&queryParameters.endDate=(\S+)", url).groups()
            content = [item for item in site.events if start <= item["StartDate"][:10] <= end]
        path.write_text(json.dumps(content), encoding="utf-8")

    monkeypatch.setattr(files, "download", download)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(uk_parliament, "date", Today)
    return site


@pytest.mark.django_db
def test_the_votes_of_the_commons(site, world_loaded):
    site.commons = {1: commons_vote(1), 2: {**commons_vote(2), "Date": None}}
    call_command("run_pipeline", "uk-commons")
    assert [issue.key for issue in Issue.objects.all()] == ["ballot/2"]
    ballot = Ballot.objects.get()
    assert (ballot.outcome, ballot.votes_for, ballot.votes_against) == ("adopted", 300, 200)
    assert ballot.valid_from_earliest == date(2024, 10, 8)
    assert ballot.url == "https://votes.parliament.uk/votes/commons/division/1"
    assert ballot.legislature.chamber.layout == "benches"
    fields = ("participant__name", "group__name", "position", "by_proxy", "reason")
    assert set(ballot.votes.values_list(*fields)) == {
        ("Ann Example", "Labour", "for", True, ""),
        ("Bob Sample", "Conservative", "against", False, ""),
        ("Cleo Other", "Conservative", "not_voting", False, ""),
        ("Dan Teller", "Labour", "not_voting", False, "Compte les voix"),
    }
    assert set(ballot.group_results.values_list("group__color", "members")) == {
        ("#d50000", 2),
        ("#0063ba", 2),
    }


def test_voting_on_both_sides_is_an_abstention(tmp_path, site):
    both = commons_member(CLEO)
    site.commons = {1: commons_vote(1, Ayes=[both, commons_member(ANN)], Noes=[both])}
    provider = uk_parliament.CommonsVotesProvider(59)
    provider.fetch(None, tmp_path / "file")
    ballot = list(provider.read(tmp_path / "file"))[-1]
    assert {vote.person.code: vote.position for vote in ballot.votes} == {
        "1": "for",
        "3": "abstention",
        "4": "not_voting",
    }


@pytest.mark.django_db
def test_only_new_and_corrected_votes_are_asked_again(site, world_loaded):
    site.commons = {code: commons_vote(code) for code in range(1, 28)}
    call_command("run_pipeline", "uk-commons")
    assert Ballot.objects.count() == 27  # More than a page of the list.
    site.asked.clear()
    site.commons[5] = commons_vote(5, ayes=301, PublicationUpdated="2024-10-09T09:00:00")
    call_command("run_pipeline", "uk-commons")
    assert [url[-7:] for url in site.asked if "/division/" in url] == ["/5.json"]
    assert Ballot.objects.current().get(code="5").votes_for == 301


@pytest.mark.parametrize(
    ("values", "outcome", "kind"),
    [
        ({"ayes": 200, "noes": 300}, "rejected", ""),
        # The chair decides, and the source does not say how.
        ({"ayes": 200, "noes": 200}, "unknown", ""),
        ({"ayes": 1, "noes": 33}, "unknown", "Quorum non atteint"),
        ({"ayes": 68, "noes": 15, "Title": "Closure"}, "rejected", ""),
        ({"ayes": 298, "noes": 56, "Title": "Early Parliamentary General Election"},
         "rejected", ""),
        ({"ayes": 438, "noes": 20, "Title": "Early Parliamentary General Election Bill"},
         "adopted", ""),
        ({"DoubleMajorityAyeCount": 100, "DoubleMajorityNoCount": 150}, "rejected",
         "Double majorité"),
        ({"DoubleMajorityAyeCount": 150, "DoubleMajorityNoCount": 100}, "adopted",
         "Double majorité"),
        ({"DoubleMajorityAyeCount": 150, "DoubleMajorityNoCount": 150}, "unknown",
         "Double majorité"),
        ({"IsDeferred": True}, "adopted", "Vote différé"),
    ],
)  # fmt: skip
def test_the_result_of_the_commons(tmp_path, site, values, outcome, kind):
    site.commons = {1: commons_vote(1, **values)}
    provider = uk_parliament.CommonsVotesProvider(59)
    provider.fetch(None, tmp_path / "file")
    ballot = list(provider.read(tmp_path / "file"))[-1]
    assert (ballot.outcome, ballot.kind) == (outcome, kind)


@pytest.mark.django_db
def test_the_votes_of_the_lords(site, world_loaded):
    site.lords = [lords_vote(7), lords_vote(8, isInquorate=True, amendmentMotionNotes=None)]
    call_command("run_pipeline", "uk-lords")
    found = Ballot.objects.order_by("code").values_list("title", "outcome", "kind")
    assert list(found) == [
        ("Water Bill · Amendment 12A", "adopted", ""),
        ("Water Bill", "unknown", "Quorum non atteint"),
    ]
    ballot = Ballot.objects.get(code="7")
    # Those who did not vote are not listed, so the size of the groups is not known.
    assert set(ballot.group_results.values_list("group__name", "members", "votes_for")) == {
        ("Labour", None, 2),
        ("Conservative", None, 0),
    }
    assert ballot.votes.get(participant__code="9").group is None
    assert Legislature.objects.get().name == "59th Parliament"
    assert len(site.asked) == 2  # From July, a file for each quarter.


@pytest.mark.django_db
def test_the_sittings(site, world_loaded):
    site.events = [
        event("2024-10-08", "", "Legislation", "A bill:\nsecond reading"),
        event("2024-10-08", "14:30", "Oral questions", "Health"),
        event("2024-10-08", "22:00", "Estimated rising time", ""),
        event("2024-10-08", "10:00", "Oral questions", "Not here", Type="Westminster Hall"),
        event("2024-10-09", "11:30", "Debate", "Gone", CancelledDate="2024-10-01T00:00:00"),
        event("2024-10-21", "00:00", "Debate", "To come"),
    ]
    call_command("run_pipeline", "uk-commons-sittings")
    held, planned = Sitting.objects.order_by("code")
    assert (held.starts_at, held.time_known) == (datetime(2024, 10, 8, 13, 30, tzinfo=UTC), True)
    assert (held.status, planned.status) == ("confirmed", "planned")
    assert held.ends_at is None and not planned.time_known
    assert held.url == "https://hansard.parliament.uk/commons/2024-10-08"
    assert list(held.agenda.values_list("title", flat=True)) == [
        "Legislation · A bill: second reading",
        "Oral questions · Health",
    ]
    site.commons = {1: commons_vote(1)}
    call_command("run_pipeline", "uk-commons")
    assert Ballot.objects.get().sitting == held


def test_the_periods_of_a_past_parliament():
    periods = uk_parliament.LordsVotesProvider(56)._get_periods(date(2017, 4, 27), months=3)
    assert periods[0] == (date(2015, 5, 18), date(2015, 6, 30))
    assert periods[-1] == (date(2017, 4, 1), date(2017, 4, 27))
    assert len(periods) == 9
