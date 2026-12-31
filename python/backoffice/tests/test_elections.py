"""The referendums of France, with small answers in the form of the real workbooks."""

import json
from datetime import date
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.utils import timezone
from django_data_bridge.models import Issue, PipelineState
from django_elections.models import Election, Result
from django_geography_core.models import (
    CodeScheme,
    Perspective,
    RelationType,
    Territory,
    TerritoryCode,
    TerritoryRelation,
)
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from worldincontext.politics.elections.records import ResultRecord, add_up
from worldincontext.providers import french_referendums
from worldincontext.providers.french_places import commune, department, place_of

HEADER = ["Code du département", "Libellé du département", "Inscrits", "Abstentions", "Votants"]
HEADER += ["Blancs et nuls", "Exprimés", "Oui", "Voix", "Non", "Voix"]
TOWNS = [HEADER[0], HEADER[1], "Code commune", "Libellé de la commune", *HEADER[2:]]


def numbers(registered, voters, yes, no):
    return [registered, registered - voters, voters, 0.0, yes + no, "OUI", yes, "NON", no]


class Book:
    """What xlrd gives, for sheets that are lists of rows."""

    def __init__(self, sheets):
        self.sheets = sheets

    def sheet_names(self):
        return list(self.sheets)

    def sheet_by_name(self, name):
        rows = self.sheets[name]
        return SimpleNamespace(nrows=len(rows), row_values=rows.__getitem__)

    def sheet_by_index(self, index):
        return self.sheet_by_name(self.sheet_names()[index])


@pytest.fixture
def workbooks(tmp_path, settings, monkeypatch):
    """The referendum of 2005 only. The answers can be changed by the test."""
    settings.MEDIA_ROOT = tmp_path / "media"
    (one,) = (r for r in french_referendums._REFERENDUMS if r.held_on.year == 2005)
    monkeypatch.setattr(french_referendums, "_REFERENDUMS", [one])
    books = {
        one.departments: {
            "Régions": [["never read"]],
            "Départements": [
                ["Référendum 2005", *[""] * 10],
                HEADER,
                [1.0, "AIN", *numbers(100.0, 80.0, 30.0, 45.0)],
                [38.0, "ISERE", *numbers(200.0, 150.0, 80.0, 60.0)],
                ["ZN", "NOUVELLE CALEDONIE", *numbers(50.0, 20.0, 15.0, 5.0)],
                ["ZZ", "FRANCAIS DE L'ETRANGER", *numbers(40.0, 10.0, 9.0, 1.0)],
            ],
        },
        one.communes: {
            "Feuil1": [
                TOWNS,
                [1.0, "AIN", 4.0, "Ambérieu-en-Bugey", *numbers(60.0, 50.0, 20.0, 25.0)],
                [1.0, "AIN", 5.0, "Fausse", *numbers(10.0, 11.0, 5.0, 5.0)],
                ["ZN", "NOUVELLE CALEDONIE", 1.0, "Ensemble", *numbers(50.0, 20.0, 15.0, 5.0)],
            ],
            "Feuil2": [],
        },
    }

    def fake_download(url, path, sha256=""):
        path.write_text(json.dumps(books[url.removeprefix(f"{french_referendums._FILES}/")]))

    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    monkeypatch.setattr(
        french_referendums.xlrd,
        "open_workbook",
        lambda file_contents, **options: Book(json.loads(file_contents)),
    )
    return books


@pytest.fixture
def places(db):
    """France, two departments of one region, and a town."""
    PipelineState.objects.update_or_create(
        code="ign-france-divisions",
        defaults={"name": "divisions", "published_at": timezone.now()},
    )
    always = TemporalRange(date(1982, 1, 1), PartialDate.open())
    drawn = Perspective.objects.create(key="reference-level-2", name="Departments")
    part_of = RelationType.objects.create(key="part-of", name="Part of")
    found = {}
    for label, scheme, code, whole in (
        ("France", "iso-3166-1-alpha-3", "FRA", None),
        ("Région", "insee-region", "82", "France"),
        ("Ain", "insee-departement", "01", "Région"),
        ("Isère", "insee-departement", "38", "Région"),
        ("Ambérieu", "insee-commune", "01004", None),
    ):
        found[label] = territory = Territory.objects.create(label=label)
        kind, _ = CodeScheme.objects.get_or_create(key=scheme, defaults={"name": scheme})
        TerritoryCode.objects.create(
            territory=territory, scheme=kind, code=code, valid=always, source="test"
        )
        if whole:
            TerritoryRelation.objects.create(
                subject=territory,
                type=part_of,
                object=found[whole],
                perspective=drawn,
                valid=always,
                source="test",
            )
    return {str(territory.pk): label for label, territory in found.items()}


def results(places):
    return {
        places[one.place_key]: (
            one.registered,
            one.voters,
            one.expressed,
            {item["choice"]: item["votes"] for item in one.votes},
        )
        for one in Result.objects.current()
    }


def test_a_referendum_has_its_result_at_every_level(workbooks, places):
    call_command("run_pipeline", "french-referendums")
    election = Election.objects.get()
    assert (election.code, election.held_on) == ("fr-referendum-2005", date(2005, 5, 29))
    assert places[election.place_key] == "France"
    assert election.question.startswith("Approuvez-vous")
    assert results(places) == {
        # The voters abroad and overseas count for the whole country.
        "France": (390, 260, 245, {"yes": 134, "no": 111}),
        "Région": (300, 230, 215, {"yes": 110, "no": 105}),
        "Ain": (100, 80, 75, {"yes": 30, "no": 45}),
        "Isère": (200, 150, 140, {"yes": 80, "no": 60}),
        "Ambérieu": (60, 50, 45, {"yes": 20, "no": 25}),
    }
    assert Source.objects.get().publisher == "Ministère de l'Intérieur"
    reasons = " ".join(Issue.objects.values_list("reason", flat=True))
    assert "More voters than registered in Fausse" in reasons
    assert "code NCL" in reasons  # It is not on this map.


def test_a_region_without_all_its_departments_has_no_result(workbooks, places):
    (sheets, _) = workbooks.values()
    sheets["Départements"] = [row for row in sheets["Départements"] if row[0] != 38.0]
    call_command("run_pipeline", "french-referendums")
    assert "Région" not in results(places)


def test_the_votes_can_be_under_the_answers(workbooks, places):
    """As in the workbook of 1992."""
    (sheets, _) = workbooks.values()
    header = [*HEADER[:7], "OUI", "", "NON", ""]
    sheets["Départements"] = [header, [1.0, "AIN", 100.0, 20.0, 80.0, 5.0, 75.0, 30.0, 0.4, 45.0]]
    call_command("run_pipeline", "french-referendums")
    assert results(places)["Ain"] == (100, 80, 75, {"yes": 30, "no": 45})


def test_the_codes_of_the_ministry_are_read():
    assert [department(code) for code in ("1", "2a", "ZA", "ZP")] == ["01", "2A", "971", "987"]
    assert place_of("987") == ("PYF", "iso-3166-1-alpha-3")
    assert place_of("974") == ("974", "insee-departement")
    assert place_of("ZZ") is None
    assert (commune("01", "4"), commune("974", "424")) == ("01004", "97424")


def test_a_number_that_a_part_lacks_is_not_added_up():
    def result(votes, **values):
        return ResultRecord(election="e", place="1", scheme="s", label="", votes=votes, **values)

    total = add_up([result({"a": 1}, voters=2, blank=1), result({"a": 2, "b": 3}, voters=5)])
    assert (total["voters"], total["blank"], total["votes"]) == (7, None, {"a": 3, "b": 3})
