"""The SQL shared with other languages must return what the loader recorded."""

import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from council.data import ADA, changes, load
from django.db import connection

from django_parliament import SCHEMA_CONTRACT_VERSION
from django_parliament.loading import DeclarationFact, ParliamentLoader
from django_parliament.models import Ballot

CONTRACT = Path(__file__).parents[3] / "contracts" / "parliament" / f"v{SCHEMA_CONTRACT_VERSION}"
DAY = date(2020, 3, 10)
pytestmark = pytest.mark.django_db


def query(name, *parameters):
    sql = re.sub(r"\$(\d)", r"%(p\1)s", (CONTRACT / f"{name}.sql").read_text())
    adapted = [
        connection.ops.adapt_datetimefield_value(value) if isinstance(value, datetime) else value
        for value in parameters
    ]
    with connection.cursor() as cursor:
        cursor.execute(sql, {f"p{i}": value for i, value in enumerate(adapted, 1)})
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


@pytest.fixture(autouse=True)
def council():
    load()


def test_a_place_leads_to_its_ballots():
    (chamber,) = query("chambers", "city", "42")
    assert chamber["name"] == "Demonstration council"
    assert query("chambers", "city", "43") == []
    (chamber,) = query("all_chambers")
    assert chamber["code"] == "demo-council"
    assert query("legislatures", "demo-council")[0]["name"] == "First council (demo)"
    (days,) = query("ballot_days", "demo-council", date(2021, 1, 1))
    assert (str(days["latest"]), days["previous"], days["next"]) == ("2020-03-10", None, None)
    (before,) = query("ballot_days", "demo-council", date(2020, 1, 1))
    assert (before["latest"], str(before["next"])) == (None, "2020-03-10")
    rows = sorted(query("ballots", "demo-council", DAY), key=lambda row: row["number"])
    assert [(row["outcome"], row["votes_for"]) for row in rows] == [
        ("adopted", 1),
        ("rejected", None),
    ]


def test_a_ballot_with_its_votes():
    field = Ballot._meta.get_field("record_id")
    key = field.get_db_prep_value(Ballot.objects.get(code="b1").record_id, connection)
    (row,) = query("ballot", key)
    assert (row["title"], row["sitting"], row["detail"]) == ("Budget 2020 (demo)", "s1", "full")
    assert row["source_publisher"] == "Demonstration"
    assert {(g["name"], g["position"]) for g in query("ballot_groups", key)} == {
        ("Reds", "for"),
        ("Blues", "against"),
    }
    votes = {vote["name"]: vote for vote in query("ballot_votes", key)}
    assert (votes["Ben"]["position"], votes["Ben"]["intended"]) == ("abstention", "for")
    assert votes["Cleo"]["by_proxy"] and votes["Cleo"]["group_code"] == "blue"


def test_the_votes_of_a_person():
    (vote,) = query("person_votes", "demo", "0", DAY, 10)
    assert (vote["position"], vote["title"]) == ("for", "Budget 2020 (demo)")
    assert query("person_votes", "demo", "0", date(2020, 3, 9), 10) == []


def test_a_sitting_with_its_agenda_and_its_report():
    period = datetime(2020, 3, 10, tzinfo=UTC), datetime(2020, 3, 11, tzinfo=UTC)
    (sitting,) = query("sittings", "demo-council", *period)
    assert sitting["has_report"] and sitting["status"] == "confirmed"
    assert len(query("agenda", "demo-council", *period)) == 2
    (speech,) = query("speeches", "demo-council", "s1", 1, 10)
    assert (speech["speaker"], speech["code"]) == ("Ada", "0")


def test_the_declaration_known_on_a_day():
    assert query("declaration", "demo", "0", date(2020, 2, 19)) == []  # Filed, not published.
    (declaration,) = query("declaration", "demo", "0", DAY)
    assert (declaration["role"], str(declaration["filed_on"])) == (
        "Councillor (demo)",
        "2020-02-01",
    )
    interests = {row["kind"]: row for row in query("interests", declaration["version"])}
    assert interests["leadership"]["organization"] == "Demo Water Ltd"
    assert (interests["leadership"]["starts"], interests["leadership"]["ends"]) == ("2018-05", "")


def test_those_who_voted_lately_and_what_they_declare():
    ada, ben = sorted(query("network_people", DAY, DAY), key=lambda row: row["name"])
    assert (ada["scheme"], ada["code"], ada["chamber"]) == ("demo", "0", "demo-council")
    assert (ada["group_name"], ada["group_color"]) == ("Reds", "#cc0000")
    # Cleo voted too, but declared nothing.
    assert ben["name"] == "Ben"
    interests = {
        (row["version"], row["kind"], row["organization"])
        for row in query("network_interests", DAY)
    }
    assert interests == {
        (ada["version"], "leadership", "Demo Water Ltd"),
        (ada["version"], "shareholding", "Demo Bank"),
        (ben["version"], "shareholding", "DEMO BANK"),
    }


def test_nobody_is_linked_before_their_declaration_or_after_their_last_votes():
    before = date(2020, 2, 19)  # That of Ada is filed, not published.
    assert query("network_people", before, before) == []  # No ballot yet.
    assert len({row["version"] for row in query("network_interests", before)}) == 1
    after = date(2020, 3, 11)
    assert query("network_people", after, after) == []


def test_only_the_last_declaration_counts():
    replaced = DeclarationFact(
        person=ADA, code="d3", filed_on=date(2020, 3, 1), interests=()
    )  # fmt: skip
    ParliamentLoader("demo-minutes").apply(changes({"later": replaced}), {})
    kept = {row["organization"] for row in query("network_interests", DAY)}
    assert kept == {"DEMO BANK"}
