"""The sink of django-data-bridge, called here without it."""

from datetime import date
from types import SimpleNamespace
from uuid import UUID

import pytest
from django.contrib.gis.geos import GEOSGeometry
from django.db import transaction
from django_temporal_core import PartialDate, TemporalRange

from django_geography_core.loading import (
    CodeFact,
    EmblemFact,
    EmblemImageFact,
    EmblemImageLoader,
    NameFact,
    RelationFact,
    ShapeFact,
    TerritoryFact,
    TerritoryLoader,
    TypeFact,
)
from django_geography_core.models import (
    CodeScheme,
    EmblemImage,
    GeometryVersion,
    Perspective,
    RelationType,
    Territory,
    TerritoryCode,
    TerritoryEmblem,
    TerritoryName,
    TerritoryRelation,
    TerritoryType,
    TypeAssignment,
)
from django_geography_core.succession import find_takeovers

pytestmark = pytest.mark.django_db(transaction=True)

PAST = TemporalRange(date(1950, 1, 1), date(2000, 1, 1))
NOW = TemporalRange(date(2000, 1, 1), PartialDate.open())


@pytest.fixture(autouse=True)
def vocabulary():
    Perspective.objects.create(key="view", name="View")
    CodeScheme.objects.create(key="register", name="Register")
    TerritoryType.objects.create(key="zone", name="Zone")
    RelationType.objects.create(key="part-of", name="part of")


def box(west, east, south=0, north=10):
    return GEOSGeometry(
        f"POLYGON(({west} {south}, {east} {south}, {east} {north}, {west} {north}, {west} {south}))"
    )


def shape(territory, *bounds, valid=NOW, source="v1"):
    return ShapeFact(
        territory=territory,
        perspective="view",
        geometry=bytes(box(*bounds).wkb),
        valid=valid,
        source=source,
    )


def name(territory, text, valid=NOW):
    return NameFact(territory=territory, language="en", name=text, valid=valid, source="v1")


def load(created=None, updated=None, withdrawn=(), targets=None, source="test", kept=None):
    changes = SimpleNamespace(
        created=created or {},
        updated=updated or {},
        withdrawn=list(withdrawn),
        kept=kept or {},
    )
    with transaction.atomic():
        return TerritoryLoader(source).apply(changes, targets or {})


NORTH = TerritoryFact(label="North")


def test_every_kind_of_fact_is_recorded():
    facts = {
        "north": NORTH,
        "all": TerritoryFact(label="All"),
        "name": name("north", "North"),
        "shape": shape("north", 0, 10),
        "code": CodeFact(territory="north", scheme="register", code="N", valid=NOW, source="v1"),
        "type": TypeFact(
            territory="north", type="zone", perspective="view", valid=NOW, source="v1"
        ),
        "relation": RelationFact(
            subject="north",
            type="part-of",
            object="all",
            perspective="view",
            valid=NOW,
            source="v1",
        ),
    }
    targets, failures = load(facts)
    assert failures == {}
    assert targets.keys() == facts.keys()
    north = Territory.objects.get(label="North")
    assert targets["north"] == f"territory:{north.pk}"
    for model in (TerritoryName, GeometryVersion, TerritoryCode, TypeAssignment):
        assert model.objects.get().territory == north
    assert str(TerritoryRelation.objects.get()) == "North part of All"


def test_identifiers_are_the_same_in_every_database():
    targets, _ = load({"north": NORTH})
    first = Territory.objects.get()
    first.delete()
    assert load({"north": NORTH})[0] == targets
    assert load({"north": NORTH}, source="other")[0] != targets


def test_a_revision_keeps_the_history():
    targets, _ = load(
        {"north": NORTH, "name": name("north", "Nort"), "gone": name("north", "Old", PAST)}
    )
    before = TerritoryName.objects.get(name="Nort")
    changed, failures = load(
        updated={"name": name("north", "North")}, withdrawn=["gone"], targets=targets
    )
    assert failures == {}
    current = TerritoryName.objects.current().get()
    assert (current.name, current.record_id) == ("North", before.record_id)
    assert changed == {"name": f"territoryname:{current.pk}"}
    assert TerritoryName.objects.count() == 3


def test_a_correction_made_by_hand_is_not_overwritten():
    targets, _ = load(
        {"north": NORTH, "name": name("north", "Nort"), "old": name("north", "O", PAST)}
    )
    for version in TerritoryName.objects.current():
        version.correct(name=f"{version.name}, corrected")
    _, failures = load(updated={"name": name("north", "North")}, withdrawn=["old"], targets=targets)
    assert failures.keys() == {"name", "old"}
    assert "by hand" in failures["name"]
    names = TerritoryName.objects.current().values_list("name", flat=True)
    assert set(names) == {"Nort, corrected", "O, corrected"}


def test_one_bad_fact_does_not_stop_the_others():
    good = {f"n{i}": TerritoryFact(label=f"N{i}") for i in range(9)}
    good |= {f"name{i}": name(f"n{i}", f"N{i}") for i in range(9)}
    bad = {
        "too long": name("n1", "x" * 300, PAST),
        "twice": name("n2", "Other"),
        "nowhere": name("n99", "N99"),
        "crossed": ShapeFact(
            territory="n1",
            perspective="view",
            geometry=bytes(GEOSGeometry("POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))").wkb),
            valid=NOW,
            source="v1",
        ),
        "unknown view": TypeFact(
            territory="n1", type="zone", perspective="none", valid=NOW, source="v1"
        ),
    }
    targets, failures = load(good | bad)
    assert targets.keys() == good.keys()
    assert failures.keys() == bad.keys()
    assert "one_per_language" in failures["twice"]
    assert TerritoryName.objects.count() == 9


def test_a_revision_that_cannot_be_recorded_leaves_the_former_version():
    targets, _ = load({"north": NORTH, "shape": shape("north", 0, 10)})
    broken = shape("north", 170, 200)
    moved, failures = load(updated={"shape": broken}, targets=targets)
    assert "in_wgs84" in failures["shape"]
    assert GeometryVersion.objects.current().get().geometry.extent == (0, 0, 10, 10)
    # The next edition of the source still finds it.
    assert moved["shape"] != targets["shape"]
    _, failures = load(updated={"shape": shape("north", 0, 20)}, targets=targets | moved)
    assert failures == {}
    assert GeometryVersion.objects.current().get().geometry.extent == (0, 0, 20, 10)


def coded(label, code, valid):
    return {
        label: TerritoryFact(label=label, codes=(("register", code, valid),)),
        f"{label} code": CodeFact(
            territory=label, scheme="register", code=code, valid=valid, source="v1"
        ),
    }


@pytest.mark.parametrize("order", [("history", "today"), ("today", "history")])
def test_two_sources_share_a_territory_that_has_the_same_code(order):
    sources = {
        "history": coded("Northland", "N", PAST),
        "today": coded("North", "N", NOW) | coded("South", "S", NOW),
    }
    for source in order:
        assert load(sources[source], source=source)[1] == {}
    assert Territory.objects.count() == 2


def test_a_code_reused_long_after_is_another_territory():
    load(coded("Old", "N", TemporalRange(date(1900, 1, 1), date(1950, 1, 1))), source="history")
    load(coded("New", "N", NOW), source="today")
    assert Territory.objects.count() == 2


def test_an_ambiguous_code_decides_nothing():
    split = date(1990, 1, 1)
    first, second = TemporalRange(PAST.start, split), TemporalRange(split, PAST.end)
    load(coded("A", "N", first) | coded("B", "N", second), source="one")
    load(coded("C", "N", PAST), source="two")
    assert Territory.objects.count() == 3


def takeovers(**options):
    labels = dict(Territory.objects.values_list("pk", "label"))
    return {
        (labels[t.successor], labels[t.predecessor], str(t.on)): round(t.share_of_predecessor, 1)
        for t in find_takeovers("view", **options)
    }


def territories(**shapes):
    """Load ``label=[(west, east, valid), …]``."""
    facts = {label: TerritoryFact(label=label) for label in shapes}
    for label, versions in shapes.items():
        for number, (west, east, valid) in enumerate(versions):
            facts[f"{label} {number}"] = shape(label, west, east, valid=valid)
    assert load(facts)[1] == {}


def test_a_merger_then_a_split():
    merged = TemporalRange(PartialDate.year(2000), PartialDate.year(2010))
    before = TemporalRange(PartialDate.year(1950), PartialDate.year(2000))
    after = TemporalRange(PartialDate.year(2010), PartialDate.open())
    territories(
        West=[(0, 10, before)],
        East=[(10, 20, before)],
        Union=[(0, 20, merged)],
        Left=[(0, 5, after)],
        Right=[(5, 20, after)],
        Neighbour=[(20, 30, before), (20, 31, TemporalRange(PartialDate.year(2000), after.end))],
    )
    assert takeovers() == {
        ("Union", "West", "2000"): 1,
        ("Union", "East", "2000"): 1,
        ("Left", "Union", "2010"): 0.2,
        ("Right", "Union", "2010"): 0.8,
    }


def test_an_absorption_and_an_independence():
    territories(
        Big=[(0, 10, PAST), (0, 30, NOW)],
        Absorbed=[(10, 20, PAST)],
        Empire=[(40, 60, PAST), (50, 60, NOW)],
        Free=[(40, 50, NOW)],
        Island=[(80, 90, NOW)],
    )
    expected = {("Big", "Absorbed", "2000-01-01"): 1, ("Free", "Empire", "2000-01-01"): 0.5}
    assert takeovers() == expected
    assert takeovers(ignored=[date(2000, 1, 1)]) == {}


def test_a_sliver_is_not_a_takeover():
    territories(Old=[(0, 10, PAST)], New=[(0, 9.2, NOW)], Next=[(9.2, 30, PAST), (9.2, 31, NOW)])
    assert takeovers() == {("New", "Old", "2000-01-01"): 0.9}


def test_facts_can_refer_to_recorded_territories():
    load({"a": NORTH, "b": TerritoryFact(label="South")})
    ids = list(Territory.objects.values_list("pk", flat=True))
    relation = RelationFact(
        subject=ids[0], type="part-of", object=ids[1], perspective="view", valid=NOW, source="v1"
    )
    targets, failures = load({"r": relation}, source="computed")
    assert failures == {}
    assert isinstance(ids[0], UUID)
    assert TerritoryRelation.objects.get().subject_id == ids[0]


def test_two_territories_that_turn_out_to_be_the_same_are_reunited():
    today = coded("North", "N", NOW) | {"shape": shape("North", 0, 10)}
    history = coded("Northland", "OTHER", PAST) | {
        "outline": name("Northland", "Northland", PAST),
        "part": RelationFact(
            subject="Southland",
            type="part-of",
            object="Northland",
            perspective="view",
            valid=PAST,
            source="v1",
        ),
        "Southland": TerritoryFact(label="Southland"),
        "south name": name("Southland", "Southland", PAST),
    }
    load(today, source="today")
    targets, failures = load(history, source="history")
    assert failures == {}
    assert Territory.objects.count() == 3
    south = TerritoryName.objects.get(name="Southland")

    # The source now gives the code of the other one. The rest of what it says did not change.
    revised = coded("Northland", "N", PAST)
    kept = {key: fact for key, fact in history.items() if key not in revised}
    written, failures = load(updated=revised, kept=kept, targets=targets, source="history")
    assert failures == {}
    north = GeometryVersion.objects.current().get().territory
    assert TerritoryName.objects.current().get(name="Northland").territory == north
    assert TerritoryRelation.objects.current().get().object == north
    assert set(TerritoryCode.objects.current().values_list("code", "territory")) == {
        ("N", north.pk)
    }
    # What does not concern it was not touched, and the past is still known.
    assert TerritoryName.objects.get(name="Southland") == south
    assert TerritoryName.objects.filter(name="Northland").count() == 2
    assert written.keys() == {"Northland", "Northland code", "outline", "part"}

    # Once reunited, nothing moves any more, whichever source is loaded again.
    same = revised | kept
    assert load(kept=same, targets=targets | written, source="history") == ({}, {})
    todays = {"North": f"territory:{north.pk}"}
    assert load(kept={"North": today["North"]}, targets=todays, source="today") == ({}, {})


def test_an_ambiguous_code_reunites_nothing():
    split = date(1990, 1, 1)
    first, second = TemporalRange(PAST.start, split), TemporalRange(split, PAST.end)
    two = coded("A", "X", first) | coded("B", "Y", second)
    targets, _ = load(two, source="one")
    load(coded("C", "N", PAST), source="two")
    revised = coded("A", "N", first) | coded("B", "N", second)
    load(updated=revised, targets=targets, source="one")
    owners = TerritoryCode.objects.current().values_list("territory__label", flat=True)
    assert sorted(owners) == ["A", "B", "C"]


def test_emblems_wait_for_their_image():
    loader = TerritoryLoader("emblems")
    territory = Territory.objects.create(label="Zone")
    fact = EmblemFact(territory=territory.pk, kind="flag", image="zone.svg", valid=NOW, source="v1")
    changes = SimpleNamespace(created={"flag": fact}, updated={}, kept={}, withdrawn=[])
    written, failures = loader.apply(changes, {})
    emblem = TerritoryEmblem.objects.get()
    assert (written, failures) == ({"flag": f"territoryemblem:{emblem.pk}"}, {})
    assert (emblem.territory, emblem.image, emblem.valid) == (territory, "zone.svg", NOW)


def test_an_image_is_replaced_then_deleted_with_its_source():
    def image(content, licence="CC0"):
        return EmblemImageFact(
            key="zone.svg",
            content=content,
            media_type="image/png",
            license=licence,
            page_url="https://example.org/zone",
        )

    def apply(targets, **changes):
        empty = {"created": {}, "updated": {}, "kept": {}, "withdrawn": []}
        return EmblemImageLoader().apply(SimpleNamespace(**empty | changes), targets)

    targets, _ = apply({}, created={"a": image(b"old")})
    apply(targets, updated={"a": image(b"new")})
    assert bytes(EmblemImage.objects.get().content) == b"new"
    _, failures = apply(targets, updated={"a": image(b"newer", licence="")})
    assert "licensed" in failures["a"]
    apply(targets, withdrawn=["a"])
    assert not EmblemImage.objects.exists()
