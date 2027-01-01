"""The careers of public figures, with invented people."""

import json
import zipfile
from datetime import date

import pytest
from data_bridge import Changes
from django.core.management import call_command
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import Dataset
from django_organizationatlas.models import OrganizationAtlasPartyRole as Role
from django_organizationatlas.models import OrganizationAtlasPerson as Person
from django_organizationatlas.models import OrganizationAtlasReference as Reference
from django_organizationatlas.partial_dates import PartialDate
from django_organizationatlas.services.person_matches import person_codes
from django_organizationatlas.services.person_sources import PersonImport, UnknownPerson
from organizationatlas.providers.europe.france import assemblee_nationale
from providerkit.api import ApiError

from worldincontext.politics.people import loading, registers
from worldincontext.politics.people.loading import PersonFact, PersonLoader
from worldincontext.providers.assemblee_persons import AssembleePersonsProvider
from worldincontext.providers.senat_persons import SenatorRecord, SenatPersonsProvider
from worldincontext.providers.wikidata_persons import WikidataPersonsProvider

BODIES = {
    "PO1": ("ASSEMBLEE", "17e législature"),
    "PO2": ("MINISTERE", "Ministère des essais"),
    "PO3": ("SENAT", "Sénat"),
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
    monkeypatch.setattr(assemblee_nationale, "_download", write)
    return people


def counts():
    run = Run.objects.filter(is_requested=True).latest("pk")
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


def senator(code, given, family, birth="1970-12-07"):
    return SenatorRecord(code, given, family, date.fromisoformat(birth))


@pytest.mark.django_db
def test_a_senator_is_recognised_by_name_and_birth_date_and_never_by_name_alone(
    source, monkeypatch
):
    seat = mandate("PM5", "SENAT", "PO3", "2020-10-01")
    source["5"] = actor("5", "Élise", "Le Témoin", seat)
    call_command("run_pipeline", "france-people")
    elise = Person.objects.get(code="5")
    listed = [
        senator("11111A", "Elise", "LE TEMOIN"),
        senator("22222B", "Élise", "Le Témoin", "1950-01-01"),
        # She was never a senator.
        senator("33333C", "Anne", "Exemple"),
    ]
    assert registers.recognise(listed) == {"11111A": elise.pk}
    # Two senators answer to that: nobody chooses.
    assert not registers.recognise([*listed, senator("44444D", "Élise", "Le Témoin")])

    def fetch(provider, dataset, path):
        path.touch()
        return "1"

    monkeypatch.setattr(SenatPersonsProvider, "fetch", fetch)
    monkeypatch.setattr(SenatPersonsProvider, "read", lambda *_: iter(listed))
    call_command("run_pipeline", "france-senators")
    assert ("senat", "11111A") in person_codes(elise)
    assert registers.known_codes(["assemblee_nationale", "senat"]) == {
        "assemblee_nationale": {"1", "5"},
        "senat": {"11111A"},
    }


def test_the_list_of_the_senate_is_read(tmp_path):
    file = tmp_path / "senators.csv"
    head = "% Requête\nMatricule,Nom usuel,Prénom usuel,Date naissance\n"
    row = "83008P,Abadie,François,1930-06-19 00:00:00.0\n000001,Ancien,Paul,\n"
    file.write_text(head + row, encoding="cp1252")
    assert list(SenatPersonsProvider().read(file)) == [
        senator("83008P", "François", "Abadie", "1930-06-19")
    ]


@pytest.mark.django_db
def test_only_the_persons_here_whose_studies_changed_are_read(source, monkeypatch):
    call_command("run_pipeline", "france-people")
    statement = {"person": "Q1", "s": "statement/Q1-1", "p": "P69", "o": "Q5"}
    asked, read = [], []

    def ask(provider, session, query):
        asked.append(query)
        if "?code" not in query:
            return [statement]
        # Q2 is not among the persons of the back office.
        return [{"person": "Q1", "code": "1"}, {"person": "Q2", "code": "2"}]

    def apply(loader, changes, targets):
        facts = {**changes.updated, **changes.created}
        read.extend(facts.values())
        return dict.fromkeys(facts, "atlas-person:1"), {}

    monkeypatch.setattr(WikidataPersonsProvider, "_ask", ask)
    monkeypatch.setattr(PersonLoader, "apply", apply)
    call_command("run_pipeline", "people-studies")
    call_command("run_pipeline", "people-studies")
    assert [(fact.source, fact.code) for fact in read] == [("wikidata", "Q1")]
    assert "wd:Q1 }" in asked[2]
    assert Dataset.objects.get(code="wikidata").license == "CC0 1.0"
    statement["o"] = "Q6"
    call_command("run_pipeline", "people-studies")
    assert len(read) == 2 and isinstance(read[1], PersonFact)


def test_a_source_that_does_not_answer_is_asked_again_later(monkeypatch):
    """Every person is asked for once, until too many in a row stay without an answer."""
    asked = []

    def read(source, codes):
        for code in codes:
            asked.append(code)
            if code == "0":
                down = ["Roles: down"]
                yield code, PersonImport(Person(pk=1), errors=down, unanswered=down)
            elif code == "1":
                yield code, PersonImport(Person(pk=2))
            else:
                yield code, ApiError("down")

    monkeypatch.setattr(loading, "import_persons", read)
    facts = {code: PersonFact("wikidata", code, "") for code in "0123456789"}
    written, failures = PersonLoader().apply(Changes(created=facts), {})
    assert written == {"1": "atlas-person:2"}
    assert failures["0"] == "Roles: down"
    assert "".join(asked) == "0123456"
    assert set(failures) == set(facts) - {"1"}


def test_the_persons_of_a_source_are_asked_for_together(monkeypatch):
    """Each one keeps its own result, and an error in the code is not hidden."""
    asked = []

    def read(source, codes):
        asked.append((source, list(codes)))
        if source == "gone":
            raise UnknownPerson("gone is not a source of persons.")
        for code in asked[-1][1]:
            yield code, answers[code]

    answers = {
        "1": PersonImport(Person(pk=1)),
        "2": UnknownPerson("2 is unknown."),
        "3": PersonImport(Person(pk=3), errors=["Photo: none"]),
    }
    monkeypatch.setattr(loading, "import_persons", read)
    updated = {"c": PersonFact("w", "3", "")}
    created = {
        "a": PersonFact("w", "1", ""),
        "x": PersonFact("gone", "9", ""),
        "b": PersonFact("w", "2", ""),
    }
    changes = Changes(created=created, updated=updated)
    written, failures = PersonLoader().apply(changes, {})
    assert asked == [("w", ["3", "1", "2"]), ("gone", ["9"])]
    assert written == {"c": "atlas-person:3", "a": "atlas-person:1"}
    assert failures == {
        "b": "2 is unknown.",
        "c/incomplete": "Photo: none",
        "x": "gone is not a source of persons.",
    }
    answers["1"] = TypeError("a mistake")
    with pytest.raises(TypeError):
        PersonLoader().apply(changes, {})
