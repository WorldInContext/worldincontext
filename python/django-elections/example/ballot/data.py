"""An invented election in two rounds and an invented referendum, with what sources leave out."""

from datetime import date
from types import SimpleNamespace

from django_temporal_core.models import Source

from django_elections.loading import (
    AffiliationRef,
    ChoiceFact,
    ElectionFact,
    ElectionLoader,
    ResultFact,
)

COUNTRY, NORTH, SOUTH = "country", "north", "south"
_BLUE = AffiliationRef(scheme="sample", code="BLU", name="Parti bleu", color="#1F6FB2")
_GREEN = AffiliationRef(scheme="sample", code="GRN", name="Parti vert", color="#2E9E5B")
_CANDIDATES = (
    ChoiceFact(code="1", name="Camille Exemple", affiliation=_BLUE),
    ChoiceFact(code="2", name="Dominique Modèle", affiliation=_GREEN),
    ChoiceFact(code="3", name="Sacha Témoin"),
)


def load_elections(kind="place", country=COUNTRY, years=(2020, 2018)):
    """The place that votes is ``country``. The two others are parts of it."""
    Source.objects.create(
        code="sample-elections",
        name="Sample elections",
        publisher="Nobody",
        url="https://example.org/elections",
        license="CC0",
        note="Made up.",
    )
    recent, old = years

    def election(code, **values):
        return ElectionFact(code=code, place_kind=kind, place_key=country, **values)

    def result(election, place, votes, **values):
        return ResultFact(
            election=election, place_kind=kind, place_key=place, label=place, votes=votes, **values
        )

    first, second, asked = "sample-1", "sample-2", "sample-referendum"
    name = f"Élection présidentielle de {recent}"
    facts = [
        election(
            first,
            kind="president",
            name=name,
            round=1,
            held_on=date(recent, 4, 5),
            choices=_CANDIDATES,
        ),
        election(
            second,
            kind="president",
            name=name,
            round=2,
            held_on=date(recent, 4, 19),
            choices=_CANDIDATES[:2],
        ),
        election(
            asked,
            kind="referendum",
            name=f"Référendum de {old}",
            question="Faut-il un exemple ?",
            held_on=date(old, 9, 16),
            choices=(ChoiceFact(code="yes", name="Oui"), ChoiceFact(code="no", name="Non")),
        ),
        result(
            first,
            country,
            {"1": 300, "2": 350, "3": 100},
            registered=1000,
            voters=800,
            blank=30,
            spoiled=20,
            expressed=750,
        ),
        result(first, NORTH, {"1": 200, "2": 200}, registered=600, voters=420, expressed=400),
        result(first, SOUTH, {"2": 150, "1": 100, "3": 100}),
        result(second, country, {"1": 401, "2": 399}, registered=1000, voters=850, expressed=800),
        result(asked, country, {"yes": 450, "no": 150}, registered=990, voters=610, expressed=600),
    ]
    created = {str(position): fact for position, fact in enumerate(facts)}
    changes = SimpleNamespace(created=created, updated={}, withdrawn=[])
    _, failures = ElectionLoader("sample-elections").apply(changes, {})
    if failures:
        raise ValueError(failures)
