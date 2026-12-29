"""An invented council: none of these people or votes is real."""

from datetime import UTC, date, datetime
from types import SimpleNamespace

from django_parliament.loading import (
    BallotFact,
    CastVote,
    DeclarationFact,
    DeclaredInterest,
    GroupCount,
    GroupFact,
    Item,
    LegislatureFact,
    ParliamentLoader,
    Passage,
    Person,
    ReportFact,
    SittingFact,
    TextFact,
)
from django_parliament.models import Chamber, Source

ADA, BEN, CLEO = (Person("demo", str(n), name) for n, name in enumerate(("Ada", "Ben", "Cleo")))
IN_CHAMBER = {"chamber": "demo-council"}


def changes(created=None, updated=None, withdrawn=()):
    """The shape that django-data-bridge gives to a sink."""
    return SimpleNamespace(created=created or {}, updated=updated or {}, withdrawn=withdrawn)


def ballot(**values):
    defaults = {
        **IN_CHAMBER,
        "legislature": "1",
        "code": "b1",
        "number": 1,
        "held_on": date(2020, 3, 10),
        "title": "Budget 2020 (demo)",
        "outcome": "adopted",
        "detail": "full",
        "sitting": "s1",
        "text": "t1",
        "votes_for": 1,
        "votes_against": 1,
        "abstentions": 1,
        "groups": (GroupCount("red", "for", 2, 1, 0, 1), GroupCount("blue", "against", 1, 0, 1, 0)),
        "votes": (
            CastVote(ADA, "for", "red"),
            CastVote(BEN, "abstention", "red", intended="for"),
            CastVote(CLEO, "against", "blue", by_proxy=True),
        ),
    }
    return BallotFact(**{**defaults, **values})


def facts():
    morning = datetime(2020, 3, 10, 9, tzinfo=UTC)
    return {
        "ballot": ballot(),
        "other": ballot(
            code="b2",
            number=2,
            title="Amendment (demo)",
            outcome="rejected",
            groups=(),
            votes=(),
            detail="none",
            votes_for=None,
            votes_against=None,
            abstentions=None,
        ),  # fmt: skip
        "report": ReportFact(
            **IN_CHAMBER,
            sitting="s1",
            passages=(
                Passage("The sitting is open.", speaker="The chair"),
                Passage("I support this budget.", "Ada", ADA, "Budget 2020 (demo)"),
            ),
        ),
        "sitting": SittingFact(
            **IN_CHAMBER,
            code="s1",
            title="First sitting (demo)",
            starts_at=morning,
            ends_at=morning.replace(hour=12),
            status="confirmed",
            agenda=(Item("Budget 2020 (demo)", "t1"), Item("Questions")),
        ),
        "next": SittingFact(
            **IN_CHAMBER,
            code="s2",
            title="Second sitting (demo)",
            starts_at=datetime(2020, 6, 20, 9, tzinfo=UTC),
        ),
        "declaration": DeclarationFact(
            person=ADA,
            code="d1",
            role="Councillor (demo)",
            filed_on=date(2020, 2, 1),
            published_on=date(2020, 2, 20),
            url="https://example.org/declarations/1",
            interests=(
                DeclaredInterest("leadership", "Demo Water Ltd", "Director", "2018-05"),
                DeclaredInterest("shareholding", "Demo Bank"),
            ),
        ),
        "same bank": DeclarationFact(
            person=BEN,
            code="d2",
            role="Councillor (demo)",
            filed_on=date(2020, 2, 3),
            interests=(
                DeclaredInterest("office", "Demonstration council", "Councillor"),
                DeclaredInterest("shareholding", "DEMO BANK"),
            ),
        ),
        "text": TextFact(**IN_CHAMBER, code="t1", title="Budget 2020 (demo)", kind="Budget"),
        "red": GroupFact(
            **IN_CHAMBER,
            legislature="1",
            code="red",
            name="Reds",
            short_name="R",
            color="#cc0000",
            place=2,
        ),
        "blue": GroupFact(**IN_CHAMBER, legislature="1", code="blue", name="Blues", place=1),
        "legislature": LegislatureFact(
            **IN_CHAMBER, code="1", name="First council (demo)", starts_on=date(2020, 1, 1)
        ),
    }


def load(place_kind="city", place_key="42"):
    """Load the council, and return what the loader wrote and refused."""
    Chamber.objects.create(
        code="demo-council", name="Demonstration council", place_kind=place_kind,
        place_key=place_key, timezone="Europe/Paris",
    )  # fmt: skip
    Source.objects.create(code="demo-minutes", name="Invented minutes", publisher="Demonstration")
    return ParliamentLoader("demo-minutes").apply(changes(facts()), {})
