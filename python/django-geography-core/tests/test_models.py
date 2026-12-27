from datetime import date

import pytest
from django.apps import apps
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.db import IntegrityError
from django.utils import timezone
from django_boosted.models import AuditMixin
from django_temporal_core import PartialDate, TemporalRange

from django_geography_core.models import (
    CodeScheme,
    GeometryVersion,
    Perspective,
    RelationType,
    Territory,
    TerritoryCode,
    TerritoryName,
    TerritoryRelation,
    TerritoryType,
    TypeAssignment,
)

# Knowledge time is the transaction time, so each step needs its own transaction.
pytestmark = pytest.mark.django_db(transaction=True)

SINCE_2000 = TemporalRange(date(2000, 1, 1), PartialDate.open())
SQUARE = "POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"
WIDER = "POLYGON((0 0, 2 0, 2 1, 0 1, 0 0))"
FACT = {"valid": SINCE_2000, "source": "test"}


@pytest.fixture
def zone():
    return Territory.objects.create(label="Zone A")


@pytest.fixture
def other():
    return Territory.objects.create(label="Zone B")


@pytest.fixture
def view():
    return Perspective.objects.create(key="operations", name="Operations")


def shape(zone, view, wkt=SQUARE, srid=4326, **fact):
    return GeometryVersion.objects.create(
        territory=zone,
        perspective=view,
        geometry=GEOSGeometry(wkt, srid=srid),
        **(FACT | fact),
    )


def area(day, known_at=None):
    return GeometryVersion.objects.as_of(day, known_at).get().geometry.area


def test_border_change_and_correction(zone, view):
    first = shape(zone, view)
    second = first.change(on=date(2010, 1, 1), geometry=GEOSGeometry(WIDER, srid=4326))
    before = timezone.now()
    second.correct(geometry=GEOSGeometry(SQUARE, srid=4326), source="better survey")
    assert area(date(2009, 12, 31)) == 1
    assert area(date(2010, 1, 1)) == 1
    assert area(date(2010, 1, 1), before) == 2


def test_one_certain_shape_per_perspective(zone, view):
    shape(zone, view)
    shape(zone, Perspective.objects.create(key="sales", name="Sales"), WIDER)
    with pytest.raises(IntegrityError, match="one_per_view"):
        shape(zone, view, WIDER)


@pytest.mark.parametrize(
    ("wkt", "constraint"),
    [
        ("POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))", "valid_shape"),
        # PostGIS leaves the bounding box of an empty shape undefined, so either may fire first.
        ("POLYGON EMPTY", "valid_shape|in_wgs84"),
        ("POINT(652000 6862000)", "in_wgs84"),
    ],
)
def test_unusable_shapes_are_refused(zone, view, wkt, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        shape(zone, view, wkt)


def test_projected_shapes_are_converted_and_the_whole_world_fits(zone, other, view):
    shape(zone, view, "POINT(652000 6862000)", srid=2154)
    stored = GeometryVersion.objects.get().geometry
    assert (round(stored.x), round(stored.y)) == (2, 49)
    shape(other, view, "POLYGON((-180 -90, 180 -90, 180 90, -180 90, -180 -90))")


def test_a_code_can_be_reused_later_but_not_shared(zone, other):
    scheme = CodeScheme.objects.create(key="depot", name="Depot")
    until_2005 = TemporalRange(date(2000, 1, 1), date(2005, 1, 1))
    code = {"scheme": scheme, "code": "A1", "source": "test"}
    TerritoryCode.objects.create(territory=zone, valid=until_2005, **code)
    reused = TerritoryCode.objects.create(
        territory=other, valid=TemporalRange(date(2005, 1, 1), PartialDate.open()), **code
    )
    assert TerritoryCode.objects.as_of(date(2006, 1, 1)).get() == reused
    with pytest.raises(IntegrityError, match="one_territory"):
        TerritoryCode.objects.create(territory=zone, **code, valid=SINCE_2000)


def test_one_usual_name_per_language(zone):
    TerritoryName.objects.create(territory=zone, language="fr", name="Nord", **FACT)
    TerritoryName.objects.create(territory=zone, language="en", name="North", **FACT)
    with pytest.raises(IntegrityError, match="one_per_language"):
        TerritoryName.objects.create(territory=zone, language="fr", name="Septentrion", **FACT)


@pytest.mark.parametrize("language", ["FR", "french language", ""])
def test_language_must_be_a_tag(zone, language):
    with pytest.raises(IntegrityError, match="language"):
        TerritoryName.objects.create(territory=zone, language=language, name="Nord", **FACT)


def test_a_source_is_required(zone):
    with pytest.raises(IntegrityError, match="sourced"):
        TerritoryName.objects.create(territory=zone, language="fr", name="N", valid=SINCE_2000)


def test_several_hierarchies(zone, other, view):
    parent = Territory.objects.create(label="Parent")
    for key, target in [("delivered-from", other), ("billed-with", parent)]:
        relation = RelationType.objects.create(key=key, name=key)
        TerritoryRelation.objects.create(
            subject=zone, type=relation, object=target, perspective=view, **FACT
        )
    current = TerritoryRelation.objects.as_of(date(2020, 1, 1)).filter(subject=zone)
    assert current.get(type__key="billed-with").object == parent
    duplicate = {"subject": zone, "type": relation, "perspective": view, **FACT}
    with pytest.raises(IntegrityError, match="no_duplicate"):
        TerritoryRelation.objects.create(object=parent, **duplicate)
    with pytest.raises(IntegrityError, match="not_itself"):
        TerritoryRelation.objects.create(object=zone, **duplicate)


def test_a_type_can_be_disputed_and_change(zone, view):
    rural, urban = (TerritoryType.objects.create(key=k, name=k) for k in ("rural", "urban"))
    first = TypeAssignment.objects.create(territory=zone, type=rural, perspective=view, **FACT)
    first.change(on=PartialDate.year(2010), type=urban)
    sales = Perspective.objects.create(key="sales", name="Sales")
    TypeAssignment.objects.create(territory=zone, type=rural, perspective=sales, **FACT)
    day = date(2015, 1, 1)
    found = TypeAssignment.objects.as_of(day).values_list("perspective__key", "type__key")
    assert set(found) == {("operations", "urban"), ("sales", "rural")}


def test_demo_compares_two_dates(capsys):
    call_command("demo")
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "1980-06-01: France, Allemagne de l'Ouest, Allemagne de l'Est",
        "2020-06-01: France, Allemagne",
    ]


def test_admin_adds_and_shows_versions(admin_client, zone, view):
    url = "/admin/geography/geometryversion/"
    assert admin_client.get(f"{url}add/").status_code == 200
    data = {
        "territory": zone.pk,
        "perspective": view.pk,
        "geometry": SQUARE,
        "source": "test",
        "valid_from_earliest": "2000-01-01",
        "valid_from_latest": "2000-01-01",
        "valid_from_precision": "day",
        "valid_to_precision": "open",
    }
    response = admin_client.post(f"{url}add/", data)
    assert response.status_code == 302, response.context["errors"]
    version = GeometryVersion.objects.get()
    assert version.valid == SINCE_2000
    assert "Zone A" in admin_client.get(url).text
    detail = admin_client.get(f"{url}{version.pk}/change/")
    assert detail.status_code == 200
    assert "POLYGON" not in detail.text
    # A second certain shape is reported in the form rather than crashing.
    refused = admin_client.post(f"{url}add/", data)
    assert refused.status_code == 200
    assert "one_per_view" in str(refused.context["errors"])
    assert admin_client.post(f"{url}add/", data | {"territory": ""}).status_code == 200


def test_admin_corrects_a_shape(admin_client, zone, view):
    version = shape(zone, view)
    url = f"/admin/geography/geometryversion/{version.pk}"
    data = {
        "territory": zone.pk,
        "perspective": view.pk,
        "geometry": f"SRID=4326;{WIDER}",
        "source": "better survey",
        "valid_from_earliest": "2000-01-01",
        "valid_from_latest": "2000-01-01",
        "valid_from_precision": "day",
        "valid_to_precision": "open",
    }
    form = admin_client.get(f"{url}/record-correction/").context["adminform"].form
    assert form["geometry"].value() == version.geometry
    response = admin_client.post(f"{url}/record-correction/", data)
    assert response.status_code == 302, response.context["errors"]
    assert area(date(2020, 1, 1)) == 2
    assert admin_client.get(f"{url}/versions-view/").status_code == 200


def test_admin_links_a_territory_to_its_facts(admin_client, zone, view):
    shape(zone, view)
    page = admin_client.get(f"/admin/geography/territory/{zone.pk}/change/").text
    link = f"/admin/geography/geometryversion/?territory__id__exact={zone.pk}"
    assert link in page
    assert "Zone A" in admin_client.get(link).text


def test_every_model_is_audited():
    assert all(issubclass(m, AuditMixin) for m in apps.get_app_config("geography").get_models())


@pytest.mark.parametrize(
    "model",
    [
        "territory",
        "perspective",
        "codescheme",
        "territorytype",
        "relationtype",
        "territoryname",
        "territorycode",
        "typeassignment",
        "territoryrelation",
    ],
)
def test_admin_pages_open(admin_client, model):
    for page in ("", "add/", "?q=a"):
        assert admin_client.get(f"/admin/geography/{model}/{page}").status_code == 200
