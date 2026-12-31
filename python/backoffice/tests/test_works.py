import json
import zipfile
from datetime import date

import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django_data_bridge.models import Issue, Run
from django_public_works.models import AmountKind, Place, Work
from django_temporal_core.models import Source

from worldincontext.providers.dgcl import DgclProvider

HEADER = (
    "exercice;dispositif;programme;beneficiaire_type;beneficiaire_siren;beneficiaire_dep;"
    "beneficiaire_nom;beneficiaire_code_insee;intitule;cout_ht;subvention;taux"
)
JOUGNE = "2025;DETR;119;commune;212503189;025;COMMUNE DE JOUGNE;25318;{};{};52567,0;0,19"
ROUNDABOUT = JOUGNE.format("Creation d'un  giratoire", "271336,0")


def feature(code, name, point):
    geometry = point and {"type": "Point", "coordinates": point}
    return {"properties": {"code_insee": code, "nom_officiel": name}, "geometry": geometry}


@pytest.fixture
def files(tmp_path, settings, monkeypatch):
    """Small answers with the form of the real ones: no test uses the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    answers = {
        "2025": [ROUNDABOUT],
        ":chef_lieu_de_commune&": [
            feature("25318", "Jougne", [6.39, 46.76]),
            feature("01001", "Ailleurs", [4.9, 46.1]),
        ],
        ":chef_lieu_de_commune_associee_ou_deleguee&": [
            feature("25318", "Ancienne commune", [6.3, 46.7]),
            feature("69195", "Saint-Didier-sous-Riverie", [4.60854309, 45.59633357]),
        ],
        ":departement&": [feature("25", "Doubs", None)],
        ":collectivite_territoriale&": [
            feature("6AE", "Collectivité européenne d'Alsace", None),
            feature("25D", "Doubs", None),
        ],
    }

    def fake_download(url, path, sha256=""):
        url = url.replace("%3A", ":")
        if url.startswith(DgclProvider.dataset_url):
            name = "liste-projets-dotations-investissement-local-{}.csv"
            years = [key for key in answers if key.isdigit()]
            resources = [
                {"url": f"https://static/{name.format(y)}", "last_modified": "2026-07-24T14:22"}
                for y in years
            ]
            text = json.dumps({"resources": [*resources, {"url": "https://static/notice.pdf"}]})
        elif url.endswith(".csv"):
            text = "\ufeff" + "\n".join([HEADER, *answers[url[-8:-4]]])
        else:
            (found,) = (value for key, value in answers.items() if key in url)
            start = int(url.partition("STARTINDEX=")[2].partition("&")[0])
            # One at a time, so that the pages are read.
            page = found[start : start + 1]
            text = json.dumps({"numberMatched": len(found), "features": page})
        path.write_text(text)
        return "0" * 64

    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    monkeypatch.setattr("worldincontext.providers.ign_places.download", fake_download)
    return answers


@pytest.mark.django_db
def test_a_roundabout_has_its_cost_and_its_town(files):
    call_command("run_pipeline", "dgcl-works", "ign-places")
    work = Work.objects.get()
    assert (work.title, work.program) == ("Creation d'un giratoire", "DETR")
    assert (work.owner_scheme, work.owner_code) == ("siren", "212503189")
    assert (work.valid_from_earliest, work.valid_to_latest) == (date(2025, 1, 1), date(2026, 1, 1))
    assert work.published_on == date(2026, 7, 24)
    assert work.amounts == [
        {"kind": "planned_cost", "value": "271336.00", "currency": "EUR", "with_tax": False},
        {"kind": "grant", "value": "52567.00", "currency": "EUR", "with_tax": None},
    ]
    # The present municipality wins over a former one with the same code.
    assert (work.place.name, float(work.place.latitude)) == ("Jougne", 46.76)
    places = Place.objects.filter(scheme="insee-departement")
    assert set(places.values_list("code", "latitude")) == {("25", None), ("6AE", None)}
    assert float(Place.objects.get(code="69195").longitude) == 4.608543


@pytest.mark.django_db
def test_what_the_source_does_not_say_stays_missing(files):
    files["2025"] = [
        "2025;DSIL;119;epci;200071751;67A;Ca d'Alsace;;Piscine;0,0;17000,0;",
        "2025;DSIL;119;;;20B;;0.00%;Pont;571428,5714285714;;",
        "2025;DETR;119;;;41-;Blois;;École;;;",
        "2025;DETR;119;;;nan;Nan;;Église;1,0;1,0;",
        "2025;DETR;119;commune;212503189;025;Jougne;25318;;5,0;1,0;",
        "2025;DETR;119;commune;212503189;025;Jougne;25318;Mairie;cher;1,0;",
    ]
    call_command("run_pipeline", "dgcl-works")
    found = {
        work.title: (
            work.place and work.place.code,
            {amount["kind"]: amount["value"] for amount in work.amounts},
        )
        for work in Work.objects.select_related("place")
    }
    assert found == {
        "Piscine": ("6AE", {"grant": "17000.00"}),
        "Pont": ("2B", {"planned_cost": "571428.57"}),
        "École": ("41", {}),
        "Église": (None, {"planned_cost": "1.00", "grant": "1.00"}),
    }
    reasons = " ".join(Issue.objects.values_list("reason", flat=True))
    assert "No title" in reasons and "Unreadable amounts" in reasons


@pytest.mark.django_db
def test_a_new_edition_revises_the_works_and_keeps_the_choices_of_the_admin(files):
    twice = [JOUGNE.format("Voirie", "10,0"), JOUGNE.format("Voirie", "20,0")]
    files["2025"] = [ROUNDABOUT, *twice, twice[0]]
    call_command("run_pipeline", "dgcl-works")
    assert Work.objects.count() == 3
    assert "a line twice" in Issue.objects.get().reason
    Source.objects.update(is_published=False)
    AmountKind.objects.filter(code="grant").update(name="Aide")

    files["2025"] = [*reversed(twice), JOUGNE.format("Creation d'un giratoire", "300000,0")]
    call_command("run_pipeline", "dgcl-works")
    run = Run.objects.filter(is_requested=True).first()
    assert (run.created, run.updated, run.withdrawn, run.unchanged) == (0, 1, 0, 2)
    assert Work.objects.filter(title__contains="giratoire").count() == 2
    assert not Source.objects.get().is_published
    assert AmountKind.objects.get(code="grant").name == "Aide"


def test_a_file_that_changed_form_is_refused(tmp_path):
    path = tmp_path / "archive"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("2025_2026-07-24.csv", "annee;projet\n2025;Pont\n")
    (refused,) = DgclProvider().read(path)
    assert isinstance(refused, Rejection) and "form of this file" in refused.reason


def test_no_list_at_all_is_an_error(files, tmp_path):
    del files["2025"]
    provider = DgclProvider()
    with pytest.raises(DownloadError, match="no list of projects"):
        provider.fetch(provider.describe(), tmp_path / "archive")
