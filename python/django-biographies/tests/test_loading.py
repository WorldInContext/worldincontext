from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from django_biographies.loading import BiographyLoader, CreationFact, PersonFact, StepFact
from django_biographies.models import Creation, Domain, Person, Step

pytestmark = pytest.mark.django_db
LIFE = TemporalRange(PartialDate.year(1900), PartialDate.year(1980))
UNDATED = TemporalRange(PartialDate.unknown(), PartialDate.unknown())


@pytest.fixture(autouse=True)
def vocabulary():
    Domain.objects.create(code="sciences", name="Sciences")
    Source.objects.create(code="dictionary", name="Dictionary", publisher="Academy")


def person(name="Ada", **changes):
    return PersonFact(
        **{"code": "P1", "name": name, "domains": ("sciences",), "valid": LIFE} | changes
    )


def step(title="School", **changes):
    return StepFact(**{"person": "P1", "kind": "study", "title": title, "valid": UNDATED} | changes)


def load(targets=None, **changes):
    empty = {"created": {}, "updated": {}, "withdrawn": []}
    return BiographyLoader("dictionary").apply(SimpleNamespace(**empty | changes), targets or {})


def told():
    return (
        sorted(Person.objects.current().values_list("name", flat=True)),
        sorted(Step.objects.current().values_list("title", flat=True)),
    )


def test_people_and_steps_are_created_revised_and_withdrawn():
    targets, failures = load(created={"p": person(), "s": step(), "t": step("College")})
    assert not failures and told() == (["Ada"], ["College", "School"])
    Person.objects.get().full_clean()
    first = Step.objects.get(title="School")

    revised, failures = load(
        targets, updated={"p": person("Ada B."), "s": step("Old school")}, withdrawn=["t"]
    )
    assert not failures and told() == (["Ada B."], ["Old school"])
    assert Step.objects.get(pk=revised["s"].removeprefix("step:")).record_id == first.record_id


def test_what_cannot_be_recorded_does_not_stop_the_others():
    targets, _ = load(created={"p": person()})
    _, failures = load(
        targets,
        created={
            "nowhere": step(latitude=Decimal(95), longitude=Decimal(0)),
            "empty": step(""),
            "good": step(),
        },
        updated={"p": person(domains=("sorcery",))},
    )
    assert set(failures) == {"p", "nowhere", "empty"} and "sorcery" in failures["p"]
    # The former version stays until something can replace it.
    assert told() == (["Ada"], ["School"])


def test_a_correction_by_hand_is_never_overwritten():
    targets, _ = load(created={"p": person(), "s": step()})
    Person.objects.get().correct(description="Checked")
    Step.objects.get().correct(detail="Checked")
    _, failures = load(targets, updated={"p": person("Other")}, withdrawn=["s"])
    assert set(failures) == {"p", "s"} and told() == (["Ada"], ["School"])


def test_a_person_has_known_domains():
    load(created={"p": person()})
    ada = Person.objects.get()
    for wrong in ([], ["sorcery"], "sciences"):
        ada.domains = wrong
        with pytest.raises(ValidationError, match="domains"):
            ada.full_clean()


def test_a_creation_has_authors_that_nobody_describes():
    known = {"code": "C1", "name": "Law", "valid": UNDATED, "authors": (("P9", "Someone"),)}
    good, bad = CreationFact(domain="sciences", **known), CreationFact(domain="sorcery", **known)
    targets, failures = load(created={"c": good, "x": bad})
    assert set(failures) == {"x"} and "sorcery" in failures["x"]
    creation = Creation.objects.get()
    creation.full_clean()
    assert creation.authors == [{"code": "P9", "name": "Someone"}]
    load(targets, withdrawn=["c"])
    assert not Creation.objects.current().exists()
