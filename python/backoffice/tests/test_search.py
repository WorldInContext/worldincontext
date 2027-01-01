"""What readers can find is written down after every import, from what is recorded."""

from datetime import date
from importlib.util import find_spec

import pytest
from django.core.management import call_command
from django_biographies.models import Person as Biography
from django_data_bridge.engine import create_batch, execute, next_run
from django_data_coverage.models import Dataset, SourceRule
from django_geography_core.models import (
    GeometryVersion,
    Perspective,
    RelationType,
    Territory,
    TerritoryName,
    TerritoryRelation,
)
from django_mandates.models import IdentifierScheme, Person, PersonCode
from django_organizationatlas.models import (
    OrganizationAtlasPartyRole,
    OrganizationAtlasPerson,
)
from django_organizationatlas.services.person_matches import add_person_code
from django_parliament.models import Participant, Text
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from worldincontext.geography.borders.search import MAPS
from worldincontext.geography.borders.setup import LEVELS, REFERENCE, ensure_vocabulary
from worldincontext.search.collect import Found, weigh
from worldincontext.search.models import Entry
from worldincontext.search.pipelines import Search


@pytest.fixture
def world(world_loaded):
    call_command("demo")
    Perspective.objects.filter(key="demo").update(key=REFERENCE)
    ensure_vocabulary()


def run():
    done = execute(next_run(create_batch([Search.code])))
    assert done.status == "succeeded", done.error
    return done


def since(start, end=None):
    return TemporalRange(
        PartialDate.day(date(start, 1, 1)),
        PartialDate.day(date(end, 1, 1)) if end else PartialDate.open(),
    )


def place(label, level, whole=None, *, names, valid=None):
    """Draw a territory, with ``names`` as ``(language, name, period)``."""
    valid = valid or since(1900)
    territory = Territory.objects.create(label=label)
    perspective = Perspective.objects.get(key=level)
    GeometryVersion.objects.create(
        territory=territory,
        perspective=perspective,
        geometry=GeometryVersion.objects.first().geometry,
        valid=valid,
        source="test",
    )
    for language, name, period in names:
        TerritoryName.objects.create(
            territory=territory, language=language, name=name, valid=period, source="test"
        )
    if whole:
        TerritoryRelation.objects.create(
            subject=territory,
            object=whole,
            type=RelationType.objects.get(key="part-of"),
            perspective=perspective,
            valid=valid,
            source="test",
        )
    return territory


def test_only_what_changed_is_written_again(world):
    Entry.objects.all().delete()
    run()
    first = dict(Entry.objects.values_list("pk", "name"))
    assert {"France", "Budget 2020 (demo)", "Durand Alimentation"} <= set(first.values())
    again = run()
    assert (again.created, again.updated, again.withdrawn) == (0, 0, 0)

    Text.objects.filter(code="t1").update(title="Budget for 2020")
    Text.objects.filter(code="t2").delete()
    assert run().updated == 1
    laws = dict(Entry.objects.filter(kind="law").values_list("name", "pk"))
    assert set(laws) == {"Budget for 2020"}
    assert first[laws["Budget for 2020"]] == "Budget 2020 (demo)"
    assert Entry.objects.get(name="France").pk in first


def test_a_kind_that_is_gone_leaves_the_search(world):
    run()
    Source.objects.filter(pk__in=Text.objects.values("source")).update(is_published=False)
    assert run().withdrawn == 1
    assert not Entry.objects.filter(kind="law").exists()


def test_a_former_name_leads_to_its_own_time(world):
    zaire = place(
        "Congo",
        REFERENCE,
        valid=since(1960),
        names=[
            ("fr", "Congo-Léopoldville", since(1964, 1971)),
            ("fr", "Zaïre", since(1971, 1997)),
            ("fr", "République démocratique du Congo", since(1997)),
            ("en", "Zaire", since(1971, 1997)),
            ("en", "Democratic Republic of the Congo", since(1997)),
        ],
    )
    run()
    entries = {one.name: one for one in Entry.objects.filter(key__startswith=str(zaire.pk))}
    former = entries["Zaïre"]
    assert (former.first_day, former.last_day) == (date(1971, 1, 1), date(1996, 12, 31))
    assert former.spellings == "|zaire|"
    now = entries["République démocratique du Congo"]
    assert now.key == str(zaire.pk)
    assert "|democratic republic of the congo|" in now.spellings
    assert now.translations["en"][0] == "Democratic Republic of the Congo"
    # Nobody says how it was called before 1964.
    assert entries["Congo-Léopoldville"].first_day == date(1960, 1, 1)


def test_a_city_says_where_it_is(world):
    france = Territory.objects.get(label="France")
    region = place("r", LEVELS[1], france, names=[("fr", "Bretagne", since(1900))])
    department = place("d", LEVELS[2], region, names=[("fr", "Finistère", since(1900))])
    TerritoryRelation.objects.create(
        subject=department,
        object=france,
        type=RelationType.objects.get(key="part-of"),
        perspective=Perspective.objects.get(key=LEVELS[2]),
        valid=since(1900),
        source="test",
    )
    place("c", LEVELS[3], department, names=[("fr", "Brest", since(1900))])
    run()
    found = {one.name: one for one in Entry.objects.filter(kind__in=("city", "division"))}
    assert (found["Brest"].kind, found["Brest"].detail) == ("city", "Finistère, France")
    assert found["Finistère"].detail == "Bretagne, France"
    assert found["Bretagne"].weight > found["Finistère"].weight > found["Brest"].weight


def test_someone_with_several_codes_is_found_once(world):
    ada = Person.objects.create(name="Ada")
    for scheme, code in (("demo", "0"), ("wikidata", "Q7259")):
        PersonCode.objects.create(
            person=ada,
            scheme=IdentifierScheme.objects.get_or_create(key=scheme)[0],
            code=code,
        )
    run()
    found = Entry.objects.filter(kind="person", spellings__contains="|ada|")
    assert [one.key for one in found] == ["demo/0"]  # the code of the votes


def test_only_a_code_that_opens_is_offered(world):
    """A member who never voted has a sheet when a source tells their career, and only then."""
    role = OrganizationAtlasPartyRole.objects.filter(source="demo-careers").first()
    for code, name in (("7", "Grace Career"), ("8", "Nina Nothing"), ("9", "Ada Exemple")):
        Participant.objects.create(scheme="demo", code=code, name=name)
        person = OrganizationAtlasPerson.objects.create(
            first_name=name, source="demo-careers", code=code
        )
        add_person_code(person, "demo", code, source="test")
        if code == "7":
            role.pk, role.party = None, person
            role.save()
        if code == "9":
            add_person_code(person, "wikidata", "P1", source="test")
    run()
    assert Entry.objects.get(spellings__contains="|grace career|").key == "demo/7"
    assert not Entry.objects.filter(spellings__contains="|nina nothing|").exists()
    # The code of the chamber has nothing to show for her, and the one of her life does.
    assert Entry.objects.get(spellings__contains="|ada exemple|").key == "wikidata/P1"


def test_the_widely_known_are_found_once_even_if_they_led(world):
    run()
    ada = Entry.objects.get(key="wikidata/P1")
    assert (ada.kind, ada.name) == ("person", "Ada Exemple")
    assert ada.detail == "physicienne et peintre · 1900 – 1985"
    work = Entry.objects.get(kind="creation", key="C4")
    assert (work.name, work.nature, work.detail) == ("Carnet sans date", "arts", "Ada Exemple")

    # A second source, less trusted, only gives a part of the name: it is still a way to find her.
    other = Source.objects.create(code="a-library", name="Library", publisher="Library")
    Biography.objects.create(
        source=other, code="P1", name="Adela", domains=["arts"], valid=since(1900)
    )
    for code, trust in (("a-library", "community"), ("sample-biographies", "official")):
        SourceRule.objects.create(
            dataset=Dataset.objects.create(code=code, name=code),
            domain="biographies",
            subject_kind="person",
            authority=trust,
        )
    run()
    ada = Entry.objects.get(key="wikidata/P1")
    assert ada.name == "Ada Exemple"
    assert "|adela|" in ada.spellings

    # Only a shared code says that it is the same person, never the name.
    source = Source.objects.get(code="sample-biographies")
    for code, name in (("P3", "Ben"), ("Q2124", "Valéry Exemple")):
        Biography.objects.create(
            source=source, code=code, name=name, domains=["arts"], valid=since(1926)
        )
    run()
    assert Entry.objects.filter(spellings__contains="|ben|").count() == 2
    leader = Entry.objects.get(spellings__contains="|valery exemple|")
    assert leader.key == "wikidata/Q2124"
    assert "|valery giscard d estaing|" in leader.spellings
    assert leader.detail == "Chef de l'État, France"

    Source.objects.filter(code="sample-biographies").update(is_published=False)
    run()
    assert not Entry.objects.filter(spellings__contains="|ada exemple|").exists()


def test_a_name_without_letters_cannot_be_typed():
    assert Found(kind="law", key="1", name="…").spellings == ""
    assert (
        Found(kind="law", key="1", name="Œ-n° 2", other_names=("", "Œ n 2")).spellings == "|œ n 2|"
    )


def test_a_population_never_weighs_more_than_a_country():
    assert weigh(None) == weigh(0) == 0
    assert weigh(1_000_000) == 600
    assert weigh(10**12) < MAPS[REFERENCE].least


def test_every_kind_has_its_module():
    """``collect`` looks for them by this name: a typo would hide all the results of a kind."""
    for package in (
        "geography.borders", "politics.people", "politics.parliament", "economy.companies",
        "culture.creations",
    ):  # fmt: skip
        assert find_spec(f"worldincontext.{package}.search")
