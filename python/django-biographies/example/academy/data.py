"""Made-up people of an invented country."""

from datetime import date
from decimal import Decimal

from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_biographies.models import Domain, Person, Step, StepKind


def load_biographies():
    source = Source.objects.create(
        code="sample-biographies",
        name="Dictionnaire d'exemple",
        publisher="Académie d'exemple",
        license="CC0 1.0",
        note="Personnes inventées.",
    )
    Domain.objects.create(code="sciences", name="Sciences", description="Un domaine d'exemple.")
    Domain.objects.create(code="arts", name="Arts", position=1)
    unknown = PartialDate.unknown()
    Person.objects.create(
        source=source, code="P1", name="Ada Exemple", domains=["sciences", "arts"], renown=90,
        description="physicienne et peintre", born="1900", died="1985",
        url="https://example.org/P1",
        valid=TemporalRange(PartialDate.year(1900), date(1985, 5, 2)),
    )  # fmt: skip
    Person.objects.create(
        source=source, code="P2", name="Léon Modèle", domains=["arts"], renown=40,
        born="XIIe siècle",
        valid=TemporalRange(PartialDate.century(12), PartialDate.between(
            date(1180, 1, 1), date(1220, 12, 31))),
    )  # fmt: skip
    # In the hand-drawn countries of the other examples: born in one, at work in another.
    here = {"latitude": Decimal("46.5"), "longitude": Decimal("2.5")}
    there = {"latitude": Decimal("51.5"), "longitude": Decimal("12.5")}
    for person, kind, title, place, valid in [
        ("P1", StepKind.BIRTH, "", there, TemporalRange(
            PartialDate.year(1900), PartialDate.year(1901))),
        ("P1", StepKind.STUDY, "École sans date", {}, TemporalRange(unknown, unknown)),
        ("P1", StepKind.WORK, "Laboratoire d'Exemple", here, TemporalRange(
            PartialDate.year(1930), unknown)),
        ("P1", StepKind.AWARD, "Prix d'Exemple", {}, TemporalRange(
            date(1950, 12, 10), date(1950, 12, 11))),
        ("P1", StepKind.DEATH, "", here, TemporalRange(date(1985, 5, 1), date(1985, 5, 2))),
        ("P2", StepKind.BIRTH, "", here, TemporalRange(
            PartialDate.century(12), unknown)),
    ]:  # fmt: skip
        Step.objects.create(
            source=source, person=person, kind=kind, title=title, valid=valid,
            location="Ville-Exemple" if place else "", **place,
        )  # fmt: skip
