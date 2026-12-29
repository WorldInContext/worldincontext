"""The careers of public figures, with invented people."""

import json
import zipfile
from datetime import date

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import Dataset
from django_organizationatlas.models import OrganizationAtlasPartyRole as Role
from django_organizationatlas.models import OrganizationAtlasPerson as Person
from django_organizationatlas.models import OrganizationAtlasReference as Reference
from django_organizationatlas.partial_dates import PartialDate
from django_organizationatlas.services.person_matches import person_codes
from organizationatlas.providers.europe.france.assemblee_nationale import (
    AssembleeNationaleProvider,
)

from worldincontext.providers.assemblee_persons import AssembleePersonsProvider

BODIES = {
    "PO1": ("ASSEMBLEE", "17e législature"),
    "PO2": ("MINISTERE", "Ministère des essais"),
}


def mandate(uid, kind, body, start, end=None, title="membre"):
    return {
        "uid": uid,
        "typeOrgane": kind,
        "dateDebut": start,
        "dateFin": end,
        "infosQualite": {"codeQualite": title, "libQualiteSex": title},
        "organes": {"organeRef": body},
    }


def actor(code, given, family, *mandates):
    identity = {"civ": "Mme", "prenom": given, "nom": family}
    birth = {"dateNais": "1970-12-07", "villeNais": "Ville"}
    return {
        "uid": {"#text": f"PA{code}"},
        "etatCivil": {"ident": identity, "infoNaissance": birth},
        "mandats": {"mandat": list(mandates)},
    }


@pytest.fixture
def source(monkeypatch, tmp_path):
    """What the Assembly says: change it, and the next import reads it."""
    people = {
        "1": actor("1", "Anne", "Exemple", mandate("PM1", "ASSEMBLEE", "PO1", "2024-07-07")),
        "2": actor(
            "2", "Zoé", "Modèle",
            mandate("PM2", "MINISTERE", "PO2", "2017-05-17", "2020-07-03", "Ministre"),
        ),
    }  # fmt: skip

    def write(path):
        with zipfile.ZipFile(path, "w") as file:
            for code, person in people.items():
                file.writestr(f"json/acteur/PA{code}.json", json.dumps({"acteur": person}))
            for uid, (kind, name) in BODIES.items():
                body = {"uid": uid, "codeType": kind, "libelle": name}
                file.writestr(f"json/organe/{uid}.json", json.dumps({"organe": body}))

    def fetch(provider, dataset, path):
        # OrganizationAtlas keeps its copy for a day: here each import is another day.
        (tmp_path / "assemblee_nationale.zip").unlink(missing_ok=True)
        write(path)
        return str(hash(json.dumps(people)))

    monkeypatch.setenv("ORGANIZATIONATLAS_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(AssembleePersonsProvider, "fetch", fetch)
    monkeypatch.setattr(AssembleeNationaleProvider, "fetch", lambda provider, path: write(path))
    return people


def counts():
    run = Run.objects.latest("pk")
    return run.created, run.updated, run.withdrawn, run.set_aside


@pytest.mark.django_db
def test_those_in_office_then_the_others(source):
    call_command("run_pipeline", "france-people")
    anne = Person.objects.get()
    assert (anne.full_name, anne.birth) == ("Anne Exemple", PartialDate.parse("1970-12-07"))
    deputy = anne.roles.get()
    assert (deputy.title, deputy.role.code) == ("Députée", "MEMBER_OF_PARLIAMENT")
    assert (deputy.valid_from, deputy.valid_to) == (date(2024, 7, 7), None)
    assert deputy.subject.denomination == "Assemblée nationale"
    # The votes know her by this code.
    assert ("assemblee-nationale", "PA1") in person_codes(anne)
    assert Dataset.objects.get(code="assemblee_nationale").license == "Licence Ouverte"

    call_command("run_pipeline", "france-people-past")
    zoe = Person.objects.exclude(pk=anne.pk).get()
    minister = zoe.roles.get()
    assert (minister.role.code, minister.valid_to) == ("MINISTER", date(2020, 7, 3))
    assert not Issue.objects.exists()


@pytest.mark.django_db
def test_only_what_changed_is_read_again(source):
    call_command("run_pipeline", "france-people")
    call_command("run_pipeline", "france-people")
    assert counts() == (0, 0, 0, 0)

    # A correction made by hand stays when the source says something else that is new.
    person = Person.objects.get()
    person.birth = PartialDate.parse("1970-12-08")
    person.save()
    # Someone who leaves office is still followed: the last day is recorded.
    source["1"]["mandats"]["mandat"][0]["dateFin"] = "2026-12-01"
    call_command("run_pipeline", "france-people")
    assert counts() == (0, 1, 0, 0)
    person.refresh_from_db()
    assert person.birth == PartialDate.parse("1970-12-08")
    assert Role.objects.get().valid_to == date(2026, 12, 1)


@pytest.mark.django_db
def test_a_role_given_twice_is_a_problem_to_read_and_the_person_is_still_followed(source):
    mandates = source["1"]["mandats"]["mandat"]
    mandates.append({**mandates[0], "uid": "PM9", "dateDebut": "2025-01-01"})
    seat = mandate("PM3", "ASSEMBLEE", "PO1", "2024-07-07")
    source["3"] = actor("3", "Eva", "Essai", seat)
    call_command("run_pipeline", "france-people")
    assert Role.objects.count() == 2
    assert "given twice" in Issue.objects.get().reason
    for item in (*mandates, seat):
        item["dateFin"] = "2026-12-01"
    call_command("run_pipeline", "france-people")
    assert not Role.objects.filter(valid_to=None).exists()


@pytest.mark.django_db
def test_the_meaning_of_the_roles_is_loaded_once(source):
    call_command("run_pipeline", "france-people")
    mayor = Reference.objects.get(code="MAYOR")
    assert "Maire" in mayor.variant_list
    mayor.variants = "maire\nédile"
    mayor.save()
    call_command("run_pipeline", "france-people-past")
    mayor.refresh_from_db()
    assert mayor.variant_list == ["maire", "édile"]
