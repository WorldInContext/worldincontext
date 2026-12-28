"""The Congress of the United States, with invented members and votes."""

from datetime import date

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_parliament.models import Ballot, Legislature, Participant, Vote

from worldincontext.providers import congress, files

MEMBERS = """<MemberData><members><member><member-info><bioguideID>A000001</bioguideID>
<official-name>Ann B. Example</official-name></member-info></member></members></MemberData>"""


def house_vote(kind="YEA-AND-NAY", result="Passed", choices=("Aye", "No", "Not Voting")):
    members = (("A000001", "Example", "R", "OH"), ("B000002", "Sample (TX)", "D", "TX"),
               ("C000003", "Other", "D", "NY"))  # fmt: skip
    votes = "".join(
        f'<recorded-vote><legislator name-id="{code}" party="{party}" state="{state}">{name}'
        f"</legislator><vote>{choice}</vote></recorded-vote>"
        for (code, name, party, state), choice in zip(members, choices, strict=True)
    )
    return f"""<rollcall-vote><vote-metadata><legis-num>H R 7</legis-num>
<vote-question>On Passage</vote-question><vote-type>{kind}</vote-type>
<vote-result>{result}</vote-result><action-date>8-Jan-2025</action-date>
<vote-desc>Example Act</vote-desc><vote-totals><totals-by-vote><yea-total>1</yea-total>
<nay-total>1</nay-total><present-total>0</present-total></totals-by-vote></vote-totals>
</vote-metadata><vote-data>{votes}</vote-data></rollcall-vote>"""


SENATE_VOTE = """<roll_call_vote><vote_date>January 9, 2025,  05:31 PM</vote_date>
<question>On Passage of the Bill</question>
<majority_requirement>3/5</majority_requirement>
<vote_document_text>An example.</vote_document_text>
<vote_title>S. 1, As  Amended</vote_title>
<vote_result>Cloture Motion Rejected</vote_result>
<count><yeas>1</yeas><nays/><present>1</present></count><members>
<member><last_name>Example</last_name><first_name>Ann</first_name><party>R</party>
<vote_cast>Yea</vote_cast><lis_member_id>S001</lis_member_id></member>
<member><last_name>Sample</last_name><first_name>Bob</first_name><party>ID</party>
<vote_cast>Present</vote_cast><lis_member_id>S002</lis_member_id></member>
</members></roll_call_vote>"""


@pytest.fixture
def sites(monkeypatch):
    pages = {
        "MemberData.xml": MEMBERS,
        "Session=1st&page=1": '<a href="/Votes/20254">4</a><a href="/Votes/20253">3</a>',
        "roll001.xml": house_vote("QUORUM"),
        "roll002.xml": house_vote(),
        "roll003.xml": house_vote(
            "2/3 YEA-AND-NAY", result="Failed", choices=("Nay", "Present", "Yea")
        ),
        "roll004.xml": "<xml>Error sanitizing file.</xml>",
        "vote_menu_119_1.xml": "<vote_summary><vote_number>00001</vote_number></vote_summary>",
        "vote_119_1_00001.xml": SENATE_VOTE,
    }

    def download(url, path, **options):
        [content] = [content for name, content in pages.items() if url.endswith(name)]
        path.write_text(content, encoding="utf-8")

    class Today(date):
        @classmethod
        def today(cls):
            return cls(2025, 3, 1)

    monkeypatch.setattr(files, "download", download)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(congress, "date", Today)
    return pages


@pytest.mark.django_db
def test_the_votes_of_the_house(sites, world_loaded):
    call_command("run_pipeline", "us-house-119")
    assert [issue.key for issue in Issue.objects.all()] == ["ballot/2025-4"]
    passed, failed = Ballot.objects.order_by("number")  # Nobody votes for or against in a quorum.
    assert (passed.code, passed.title, passed.kind) == (
        "2025-2",
        "H R 7 · Example Act · On Passage",
        "",
    )
    assert (passed.outcome, failed.outcome) == ("adopted", "rejected")
    assert failed.kind == "Majorité des deux tiers"
    assert passed.valid_from_earliest == date(2025, 1, 8)
    assert passed.url == "https://clerk.house.gov/Votes/20252"
    fields = ("participant__name", "group__name", "position")
    assert set(Vote.objects.filter(ballot=passed).values_list(*fields)) == {
        ("Ann B. Example", "Republican", "for"),
        ("Sample (TX)", "Democratic", "against"),  # No longer in the list of the members.
        ("Other (NY)", "Democratic", "not_voting"),
    }
    assert set(Vote.objects.filter(ballot=failed).values_list("position", flat=True)) == {
        "for",
        "against",
        "abstention",
    }


@pytest.mark.django_db
def test_the_votes_of_the_senate(sites, world_loaded):
    call_command("run_pipeline", "us-senate-119")
    ballot = Ballot.objects.get()
    assert (ballot.outcome, ballot.kind) == ("rejected", "Majorité des trois cinquièmes")
    assert (ballot.votes_for, ballot.votes_against, ballot.abstentions) == (1, 0, 1)
    assert ballot.title == "S. 1, As Amended · An example."
    assert ballot.url.endswith("/vote1191/vote_119_1_00001.htm")
    assert set(ballot.votes.values_list("participant__name", "group__name")) == {
        ("Ann Example", "Republican"),
        ("Bob Sample", "Independent"),
    }
    assert set(Participant.objects.values_list("scheme", flat=True)) == {"us-senate"}


@pytest.mark.django_db
def test_a_congress_that_has_not_started_has_no_vote(sites, world_loaded):
    call_command("run_pipeline", "us-senate-120", "us-house-120")
    assert not Ballot.objects.exists()
    names = set(Legislature.objects.values_list("name", "starts_on"))
    assert names == {("120th Congress", date(2027, 1, 3))}


@pytest.mark.parametrize(
    ("text", "outcome"),
    [
        ("Amendment Not Agreed to", "rejected"),
        ("Amendment Agreed to", "adopted"),
        ("Veto Sustained", "rejected"),
        ("Veto Overridden", "adopted"),
        ("Not Guilty", "rejected"),
        ("Decision of Chair Not Sustained", "rejected"),
        ("Point of Order Well Taken", "adopted"),
        ("Jeffries", "unknown"),
    ],
)
def test_results(text, outcome):
    assert congress._read_result(text) == outcome
