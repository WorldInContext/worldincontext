"""The Congress of the United States, with invented members and votes."""

import io
import json
import zipfile
from datetime import date

import pytest
from data_bridge import DownloadError
from django.core.management import call_command
from django_data_bridge.models import Issue, Run
from django_parliament.models import Ballot, Legislature, Participant, Text, Vote

from worldincontext.providers import congress, congress_bills, files, us_senate_copies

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


def bill(kind, number, *actions, more=""):
    """The files start with the last action."""
    rows = "".join(
        f"<item><actionDate>{day}</actionDate><text>{text}</text><actionCode>{code}</actionCode>"
        f"<sourceSystem><code>{system}</code></sourceSystem></item>"
        for day, code, text, system in reversed(actions)
    )
    return f"""<billStatus><bill><number>{number}</number><type>{kind}</type>
<introducedDate>2025-01-03</introducedDate><title>Example  Act</title><actions>{rows}</actions>
<legislationUrl>https://www.congress.gov/{kind}{number}</legislationUrl>{more}</bill></billStatus>"""


START = ("2025-01-03", "1000", "Introduced in House", 9)
BILLS = {
    "HR7": bill(
        "HR", 7, START,
        ("2025-01-05", "H11100", "Referred to a committee.", 2),
        ("2025-01-08", "8000", "Passed House.", 9),
        ("2025-01-09", "18000", "Failed in Senate.", 9),
        # The source writes them in this order, on a same day.
        ("2025-01-20", "28000", "Presented to President.", 9),
        ("2025-01-20", "17000", "Passed Senate.", 9),
        ("2025-02-01", "36000", "Signed by President.", 9),
        ("2025-02-01", "36000", "Became Public Law No: 119-1.", 9),
        more="""<laws><item><type>Public Law</type><number>119-1</number></item></laws><summaries>
<summary><actionDate>2025-02-01</actionDate><text>&lt;p&gt;&lt;b&gt;Example&lt;/b&gt;&lt;/p&gt;
&lt;p&gt;It  helps.&lt;/p&gt;</text></summary>
<summary><actionDate>2025-01-03</actionDate><text>Old</text></summary></summaries>
<textVersions><item><formats><item><url>https://www.govinfo.gov/content/pkg/BILLS-119hr7enr/xml/
BILLS-119hr7enr.xml</url></item></formats></item></textVersions>""",
    ),
    "HR8": bill("HR", 8, START),
    "HR9": "<billStatus/>",
    "S1": bill("S", 1, ("2025-01-03", "10000", "", 9), ("2025-01-08", "14000", "Reported.", 9)),
    "SRES2": bill("SRES", 2, ("2025-01-04", "17000", "Agreed to.", 9)),
}  # fmt: skip


def zipped(kind):
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("readme.txt", "")
        for name, content in BILLS.items():
            if name.rstrip("0123456789").lower() == kind:
                archive.writestr(f"BILLSTATUS-{name}.xml", content)
    return file.getvalue()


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
        if url.endswith(".zip"):
            path.write_bytes(zipped(url.rpartition("-")[2].removesuffix(".zip")))
            return
        [content] = [content for name, content in pages.items() if url.endswith(name)]
        path.write_text(content, encoding="utf-8")

    class Today(date):
        @classmethod
        def today(cls):
            return cls(2025, 3, 1)

    monkeypatch.setattr(files, "download", download)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(congress, "date", Today)
    monkeypatch.setattr(congress_bills, "date", Today)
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
def test_the_laws_of_a_congress_and_the_votes_of_both_chambers(sites, world_loaded):
    sites["vote_119_1_00001.xml"] = SENATE_VOTE.replace(
        "<count>", "<document><document_name>H.R. 7</document_name></document><count>"
    )
    call_command("run_pipeline", "us-bills-119", "us-house-119", "us-senate-119")
    assert "text/BILLSTATUS-HR9.xml" in Issue.objects.values_list("key", flat=True)
    texts = {text.code: text for text in Text.objects.all()}
    # Nothing happened to the other one after it was introduced.
    assert texts.keys() == {"119-hr-7", "119-s-1", "119-sres-2"}
    law, pending, resolution = (texts[code] for code in sorted(texts))
    assert (law.title, law.law_number) == ("H.R. 7 · Example Act", "Public Law 119-1")
    assert (law.status, pending.status, resolution.status) == ("enacted", "pending", "adopted")
    assert (law.chamber.code, pending.chamber.code) == ("us-house", "us-senate")
    assert law.summary == "Example\nIt helps."
    assert law.document_url.endswith("/BILLS-119hr7enr/html/BILLS-119hr7enr.htm")
    assert list(law.steps.values_list("kind", "body", "detail"))[:-1] == [
        ("introduced", "Chambre des représentants", "Introduced in House"),
        ("adopted", "Chambre des représentants", "Passed House."),
        ("rejected", "Sénat", "Failed in Senate."),
        ("adopted", "Sénat", "Passed Senate."),
        ("other", "", "Presented to President."),
    ]
    signed = law.steps.get(kind="enacted")
    assert signed.happened_on == date(2025, 2, 1) and "dès ce jour" in signed.detail
    chambers = law.ballots.values_list("legislature__chamber__code", flat=True)
    assert sorted(chambers) == ["us-house", "us-house", "us-senate"]


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("H R 7", ("us-house", "119-hr-7")),
        ("S.J.Res. 3", ("us-senate", "119-sjres-3")),
        ("H CON RES 14", ("us-house", "119-hconres-14")),
        ("PN11-1", ("", "")),
        ("QUORUM", ("", "")),
        (None, ("", "")),
    ],
)
def test_the_name_of_a_text(name, found):
    assert congress_bills.find_text(119, name) == found


@pytest.mark.django_db
def test_a_congress_that_has_not_started_has_no_vote(sites, world_loaded):
    call_command("run_pipeline", "us-bills-120", "us-senate-120", "us-house-120")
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


COPIED_VOTE = {
    "vote_id": "s119-1-0001", "chamber": "senate", "congress": 119, "session": 1,
    "roll_number": 1, "vote_date": "2025-01-09", "question": "On Passage of the Bill S. 1",
    "vote_title": "S. 1, As  Amended", "measure_number": "S. 1", "measure_label": "S. 1",
    "measure_title": "An example.", "amendment_purpose": None, "majority_requirement": "3/5",
    "result": "Cloture Motion Rejected", "yea_count": 1, "nay_count": 0, "present_count": 1,
}  # fmt: skip
SENATORS = """
- id: {bioguide: E000001, lis: S001}
  name: {first: Ann, last: Example}
  terms:
  - {type: sen, start: '2019-01-03', end: '2025-01-03', party: Democrat}
  - {type: sen, start: '2025-01-03', end: '2031-01-03', party: Republican}
- id: {bioguide: S000002, lis: S002}
  name: {first: Bob, last: Sample}
  terms:
  - type: sen
    start: '2021-01-03'
    end: '2027-01-03'
    party: Independent
    party_affiliations:
    - {start: '2021-01-03', end: '2024-12-31', party: Democrat}
    - {start: '2025-01-01', end: '2027-01-03', party: Independent}
- id: {bioguide: O000003}
  name: {first: Only, last: House}
"""


@pytest.mark.django_db
def test_a_copy_replaces_the_senate_when_it_refuses(sites, world_loaded, monkeypatch, tmp_path):
    sites["vote_119_1_00001.xml"] = SENATE_VOTE.replace(
        "<count>", "<document><document_name>S. 1</document_name></document><count>"
    )
    provider, official, copy = congress.SenateProvider(119), tmp_path / "1", tmp_path / "2"
    provider.fetch(provider.describe(), official)
    asked = []
    pages = {
        "votes.json": json.dumps({"votes": [COPIED_VOTE, {**COPIED_VOTE, "chamber": "house"}]}),
        "s119-1-0001.json": json.dumps({"positions": {"E000001": "Yea", "S000002": "Present"}}),
        "legislators-historical.yaml": "[]",
        "legislators-current.yaml": SENATORS,
    }

    def download(url, path, **options):
        if "senate.gov" in url:
            raise DownloadError(f"{url}: refused")
        asked.append(url.rpartition("/")[2])
        path.write_text(pages[asked[-1]])

    monkeypatch.setattr(files, "download", download)
    monkeypatch.setattr(us_senate_copies, "download", download)
    provider.find_fallback("fetch", provider.describe(), copy)
    assert list(provider.read(copy)) == list(provider.read(official))  # With the same identifiers.

    call_command("run_pipeline", "us-senate-119")
    run = Run.objects.filter(pipeline__code="us-senate-119").latest("pk")
    assert "refused" in run.source_error and run.pipeline.copied_on == date(2025, 1, 9)
    assert Ballot.objects.get().votes.count() == 2

    # What the last archive has is not asked again, except the latest votes.
    monkeypatch.setattr(congress, "_LATEST", 0)
    asked.clear()
    call_command("run_pipeline", "us-senate-119")
    assert "s119-1-0001.json" not in asked


def test_another_copy_has_the_former_congresses(monkeypatch, tmp_path):
    pages = {
        "votes.json": json.dumps({"votes": [COPIED_VOTE]}),
        "legislators-historical.yaml": "[]",
        "legislators-current.yaml": SENATORS,
        "S118_members.csv": "chamber,icpsr,bioguide_id\nPresident,9,\nSenate,1,E000001\n"
        "Senate,2,S000002\n",
        "S118_votes.csv": "rollnumber,icpsr,cast_code\n7,9,1\n7,1,6\n7,2,1\n8,1,9\n8,2,0\n",
        "S118_rollcalls.csv": "rollnumber,session,clerk_rollnumber,date,bill_number,vote_question,"
        "vote_desc,majority_requirement,vote_result,yea_count,nay_count\n"
        "7,2,1,2024-01-09,SJRES3,On the Joint Resolution,An example.,1/2,"
        "Joint Resolution Passed,1,1\n"
        "8,2,2,2024-01-10,,On the Motion,,1/2,Motion Agreed to,0,0\n",
    }
    monkeypatch.setattr(
        us_senate_copies,
        "download",
        lambda url, path: path.write_text(pages[url.rpartition("/")[2]]),
    )
    monkeypatch.setattr(congress, "latest_file", lambda provider: None)
    provider, path = congress.SenateProvider(118), tmp_path / "data"
    found = provider.find_fallback("fetch", provider.describe(), path)
    assert (found.origin, found.day) == ("voteview.com", date(2024, 1, 10))
    first, second = list(provider.read(path))[-2:]
    assert (first.code, first.text, first.outcome) == ("118-2-1", "118-sjres-3", "adopted")
    assert first.title == "On the Joint Resolution · An example."
    # The President did not vote, and a senator had another party then.
    votes = {(vote.person.code, vote.position, vote.group) for vote in first.votes}
    assert votes == {("S001", "against", "118-D"), ("S002", "for", "118-D")}
    assert (second.title, second.text, len(second.votes)) == ("On the Motion", "", 1)
