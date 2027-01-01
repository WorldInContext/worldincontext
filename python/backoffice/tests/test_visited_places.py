"""The museums, the parks and their visitors, from small files with the form of the real ones."""

import json
import zipfile

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_indicators.models import Observation
from django_infrastructures.models import Infrastructure

from worldincontext.networks.infrastructures import topics
from worldincontext.progress.collect import TopicInfo, World
from worldincontext.providers.french_museums import FrenchMuseumVisitsProvider
from worldincontext.providers.ine_tourism import IneArrivalsProvider
from worldincontext.providers.national_park_service import NationalParksProvider, ParkVisitsProvider
from worldincontext.themes import TOURISM

MUSEUMS = """Identifiant|Nom_officiel|Ville|Coordonnees
M1|musée du Louvre|Paris|48.861, 2.336
M2|musée fermé|Lyon|45.76, 4.83
M3|musée sans adresse|Nantes|
"""
VISITS = """IDPatrimostat;IDMuseofile;nom_du_musee;codeInseeCommune;annee;total
1;M1;musée du Louvre;75101;2015;100
1;M1;musée du Louvre;75101;2024;300000
2;M1;musée du Louvre;75106;2024;5
3;M2;musée fermé;69381;2015;40
3;M2;musée fermé;69381;2024;0
4;M4;musée d'outre-mer;97112;2015;7
5;M5;musée de l'Arche;97502;2015;9
5;M5;musée de l'Arche;97502;2024;9
6;;musée déclassé;44109;2024;
"""


def split(records):
    records = list(records)
    kept = [record for record in records if not isinstance(record, Rejection)]
    return kept, [record.key for record in records if isinstance(record, Rejection)]


def figures(records):
    kept, aside = split(records)
    found = {(one.country, one.valid.start.earliest.year): str(one.value) for one in kept}
    assert len(found) == len(kept)
    return found, aside


def archive_of(path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return path


@pytest.fixture
def museums(tmp_path):
    return archive_of(tmp_path / "file", {"museums.csv": MUSEUMS, "visits.csv": VISITS})


def test_the_buildings_of_a_museum_are_added_up(museums):
    found, _ = figures(FrenchMuseumVisitsProvider(by_museum=True).read(museums))
    assert found["M1", 2024] == "300005"
    # Closed in that year, or without an answer.
    assert ("M2", 2024) not in found
    assert ("6", 2024) not in found


def test_the_visits_of_a_region_are_those_of_its_museums(museums):
    records, aside = split(FrenchMuseumVisitsProvider(by_museum=False).read(museums))
    of_2015 = {
        (one.scheme, one.country): str(one.value)
        for one in records
        if one.valid.start.earliest.year == 2015
    }
    department, region = "insee-departement", "insee-region"
    assert of_2015 == {
        (department, "75"): "100", (region, "11"): "100",
        # Rhône-Alpes was still a region.
        (department, "69"): "40", (region, "82"): "40",
        (department, "971"): "7", (region, "01"): "7",
    }  # fmt: skip
    assert aside == ["M5"]


@pytest.mark.django_db
def test_the_visits_of_a_museum_follow_it(tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"

    def fake_download(url, path, sha256=""):
        path.write_text(MUSEUMS if url.endswith("museofile.csv") else VISITS, encoding="utf-8-sig")
        return sha256 or "0" * 64

    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    call_command("run_pipeline", "french-museums")
    call_command("run_pipeline", "french-museum-visits-each")

    louvre, closed = Infrastructure.objects.order_by("code")
    assert (louvre.name, louvre.category.code, louvre.rank) == ("Musée du Louvre", "large", 1)
    assert (closed.category.code, closed.place) == ("small", "Lyon")
    found = Observation.objects.filter(series__subject__key=str(louvre.record_id))
    assert sorted(int(one.value) for one in found) == [100, 300005]

    call_command("demo")
    found = topics.collect(World("demo"))
    sectors = {one.code: one.sector for one in found if isinstance(one, TopicInfo)}
    assert sectors["infrastructure:museums"] == TOURISM


def coverage(code, west, east, north, south):
    sides = {"west": west, "east": east, "north": north, "south": south}
    limits = "".join(
        f"<{side}BoundingCoordinate>{value}</{side}BoundingCoordinate>"
        for side, value in sides.items()
    )
    return (
        "<geographicCoverage>"
        f"<geographicDescription>NPS Content Unit Link: {code}</geographicDescription>"
        f"<boundingCoordinates>{limits}</boundingCoordinates></geographicCoverage>"
    )


def test_a_park_has_the_name_and_the_position_of_wikidata(tmp_path):
    parks = (
        coverage("YELL", -111, -109, 45, 44),
        coverage("WWII", -78, -76, 39, 38),
        coverage("FOBO", -110, -108, 33, 31),
        coverage("NACA", -78, -76, 39, 38),
    )
    known = {
        "YELL": {
            "name": "parc national de Yellowstone",
            "english": "Yellowstone National Park",
            "point": "Point(-110.5 44.6)",
        },
        "FOBO": {"name": "fort Bowie", "english": "Fort Bowie", "point": ""},
    }
    path = archive_of(
        tmp_path / "file",
        {"parks.xml": f"<eml>{''.join(parks)}</eml>", "names.json": json.dumps(known)},
    )
    records, aside = split(NationalParksProvider().read(path))
    assert aside == ["NACA"]
    found = {
        one.key: (one.payload.name, one.payload.category, one.payload.shape["coordinates"])
        for one in records
    }
    assert found == {
        "YELL": ("Parc national de Yellowstone", "park", [-110.5, 44.6]),
        "WWII": ("World War II Memorial", "history", [-77, 38.5]),
        "FOBO": ("Fort Bowie", "history", [-109, 32]),
    }


def test_only_the_whole_years_of_a_park_are_kept(tmp_path):
    rows = [("YELL", 2024, month, "TRV", 10) for month in range(1, 13)]
    rows += [("YELL", 2024, 1, "TNRV", 999), ("YELL", 2025, 1, "TRV", 10)]
    rows += [("FRDE", 2024, month, "TRV", 0) for month in range(1, 13)]
    path = tmp_path / "file"
    path.write_text(
        '"UnitCode","Year","Month","Statistic","Value"\n'
        + "\n".join(f'"{code}",{year},{month},"{kind}",{n}' for code, year, month, kind, n in rows),
        encoding="utf-8-sig",
    )
    assert figures(ParkVisitsProvider().read(path)) == ({("YELL", 2024): "120"}, [])


def month(year, number, value=1000.0, kind=1):
    return {"Anyo": year, "FK_Periodo": number, "Valor": value, "FK_TipoDato": kind}


def test_the_tourists_of_spain_are_those_of_twelve_months(tmp_path):
    months = [month(2015, number) for number in (10, 11, 12)]
    months += [month(2024, number) for number in range(1, 13)]
    months += [month(2025, number, kind=1 if number < 12 else 2) for number in range(1, 13)]
    months += [month(2026, number, None) for number in range(1, 13)]
    path = tmp_path / "file"
    path.write_text(
        json.dumps([{"COD": "FREG336", "Data": []}, {"COD": "FREG337", "Data": months}])
    )
    records = list(IneArrivalsProvider().read(path))
    assert [(one.valid.start.earliest.year, str(one.value), one.status) for one in records] == [
        (2024, "12000", "reported"),
        (2025, "12000", "provisional"),
    ]
