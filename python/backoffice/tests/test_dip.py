"""The bills of the Bundestag and the Bundesrat, with invented ones."""

from datetime import date

import pytest
import requests
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django_parliament.models import Ballot, Text, TextStep
from test_bundestag import cover, site  # noqa: F401

from worldincontext.providers import dip
from worldincontext.providers.dip import DipProvider, find_documents

Kind = TextStep.Kind


def bill(code, state, **more):
    return {"id": code, "titel": f"... Gesetz {code}", "beratungsstand": state, **more}


def position(code, bill, day, chamber, name, *decisions, paper=None, **more):
    return {
        "id": code,
        "vorgang_id": bill,
        "datum": day,
        "zuordnung": chamber,
        "vorgangsposition": name,
        "gang": True,
        "beschlussfassung": [
            decision if isinstance(decision, dict) else {"beschlusstenor": decision}
            for decision in decisions
        ],
        "fundstelle": {"pdf_url": paper or f"https://dserver.bundestag.de/p{code}.pdf"},
        **more,
    }


def recorded(result, tally, document):
    return {
        "beschlusstenor": result,
        "abstimmungsart": "Namentliche Abstimmung",
        "abstimm_ergebnis_bemerkung": tally,
        "dokumentnummer": document,
    }


BILLS = [
    bill(
        "100",
        "Verkündet",
        abstract="Zweck &amp; Ziel;<br />\r\n<strong>Bezug:</strong> Probe",
        initiative=["Bundesregierung"],
        verkuendung=[
            {
                "ausfertigungsdatum": "2025-07-01",
                "verkuendungsdatum": "2025-07-03",
                "einleitungstext": "Gesetz",
                "fundstelle": "BGBl I 2025, 7",
                "pdf_url": "https://www.recht.bund.de/eli/bund/BGBl_1/2025/7",
            },
            {
                "ausfertigungsdatum": "2025-08-01",
                "verkuendungsdatum": "2025-08-03",
                "einleitungstext": "Berichtigung",
                "fundstelle": "BGBl I 2025, 9",
            },
        ],
        inkrafttreten=[
            {"datum": "2027-01-01", "erlaeuterung": "im Übrigen"},
            {"datum": "2025-07-04", "erlaeuterung": "Artikel 1\r\nund 3"},
        ],
        mitteilung="Artikel 2 wartet.",
    ),
    bill("200", "Abgelehnt", initiative=["Fraktion der SPD", "Fraktion DIE LINKE"]),
    bill("300", "Bundesrat hat Zustimmung versagt", initiative=["Bayern"]),
    {"id": "400"},
]
PAPER = "https://dserver.bundestag.de/btd/21/003/2100321.pdf"
POSITIONS = [
    position("9", "100", "2025-06-05", "BT", "3. Beratung",
             recorded("Annahme in Ausschussfassung", "2:1:0, damit angenommen", "21/321")),
    position("8", "100", "2025-06-05", "BT", "2. Beratung",
             recorded("Ablehnung des Änderungsantrags", "1:2:3", "21/330"),
             "Ablehnung des Änderungsantrags", "Annahme in Ausschussfassung",
             "Annahme einer Entschließung"),
    position("1", "100", "2025-05-01", "BR", "Gesetzentwurf"),
    position("2", "100", "2025-05-02", "BR", "Gesetzentwurf", abstract="Berichtigung"),
    position("3", "100", "2025-05-10", "BR", "1. Durchgang",
             "Stellungnahme: u.a. Änderungsvorschläge"),
    position("4", "100", "2025-05-11", "BT", "Gesetzentwurf", paper=PAPER),
    position("5", "100", "2025-05-12", "BT", "1. Beratung", "Überweisung",
             ueberweisung=[{"ausschuss": "Finanzausschuss", "federfuehrung": True},
                           {"ausschuss": "Rechtsausschuss", "federfuehrung": False}]),
    position("6", "100", "2025-06-04", "BT", "Beschlussempfehlung und Bericht",
             abstract="Empfehlung: Annahme der Vorlage in Ausschussfassung; Titeländerung"),
    position("7", "100", "2025-06-04", "BT", "Bericht", gang=False),
    position("10", "100", "2025-06-20", "BR", "2. Durchgang", "Zustimmung; Entschließung"),
    position("11", "200", "2025-05-11", "BT", "Gesetzentwurf"),
    position("12", "200", "2025-06-05", "BT", "2. Beratung", "Ablehnung der Vorlage"),
    position("13", "300", "2025-06-06", "BR", "2. Durchgang", "Versagung der Zustimmung"),
]  # fmt: skip


@pytest.fixture
def api(monkeypatch):
    """Two answers a page. The last page gives the same cursor again."""
    answers = {"vorgang": BILLS, "vorgangsposition": POSITIONS}
    seen = {"status": 200, "keys": set()}

    def get(self, url, params, timeout):
        assert params["f.wahlperiode"] in (20, 21)
        seen["keys"].add(self.headers.get("Authorization"))
        items = answers[url.rpartition("/")[2]]
        start = int(params["cursor"] or 0)
        page = items[start : start + 2]
        answer = requests.Response()
        answer.status_code = seen["status"]
        following = str(start + len(page))
        body = {"numFound": seen.get("count", len(items)), "cursor": following, "documents": page}
        answer.json = lambda: body
        return answer

    monkeypatch.delenv(dip.KEY, raising=False)
    monkeypatch.setattr(requests.Session, "get", get)
    return seen


def read(tmp_path, term=21):
    provider = DipProvider(term)
    provider.fetch(provider.describe(), tmp_path / "data")
    return list(provider.read(tmp_path / "data"))


def test_a_law_from_its_first_day_to_its_application(api, tmp_path):
    law, *_ = read(tmp_path)
    assert (law.title, law.status, law.law_number) == ("Gesetz 100", "enacted", "BGBl I 2025, 7")
    assert law.kind == "Projet de loi du gouvernement" and law.opened_on == date(2025, 5, 1)
    assert law.summary == "Zweck & Ziel;\nBezug: Probe"
    assert law.document_url == "https://www.recht.bund.de/eli/bund/BGBl_1/2025/7"
    assert [(step.happened_on.isoformat(), step.kind, step.title) for step in law.steps] == [
        ("2025-05-01", Kind.INTRODUCED, "Projet transmis au Bundesrat"),
        ("2025-05-10", Kind.OTHER, "Avis sur le projet"),
        ("2025-05-11", Kind.INTRODUCED, "Dépôt au Bundestag"),
        ("2025-05-12", Kind.OTHER, "Première lecture"),
        ("2025-06-04", Kind.COMMITTEE, "Rapport de la commission"),
        ("2025-06-05", Kind.OTHER, "Rejet d'un amendement"),
        ("2025-06-05", Kind.OTHER, "Adoption en deuxième lecture"),
        ("2025-06-05", Kind.ADOPTED, "Adoption en troisième lecture"),
        ("2025-06-20", Kind.ADOPTED, "Approbation"),
        ("2025-07-01", Kind.ENACTED, "Promulgation"),
        ("2025-07-03", Kind.PUBLISHED, "Publication : BGBl I 2025, 7"),
        ("2025-08-03", Kind.OTHER, "Rectificatif : BGBl I 2025, 9"),
        ("2025-07-04", Kind.IN_FORCE, "Entrée en vigueur d'une partie"),
        ("2027-01-01", Kind.IN_FORCE, "Entrée en vigueur du reste du texte"),
    ]
    details = [step.detail for step in law.steps]
    assert details[1] == "Des changements sont proposés."
    assert details[3] == "Renvoi en commission : Finanzausschuss."
    assert details[4] == "La commission propose d'adopter le texte, tel que modifié en commission."
    assert details[5] == "Vote nominatif : 1 pour, 2 contre, 3 abstentions."
    assert details[7] == "Vote nominatif : 2 pour, 1 contre, 0 abstention."
    assert details[12] == (
        "Selon la source : Artikel 1 und 3. Précision de la source : Artikel 2 wartet."
    )
    assert details[13] == ""


def test_the_bills_that_did_not_become_laws(api, tmp_path):
    _, refused, blocked, unreadable = read(tmp_path)
    assert (refused.status, refused.steps[-1].title) == ("rejected", "Rejet en deuxième lecture")
    assert refused.kind == "Proposition de loi (SPD, DIE LINKE)"
    # Until the end of the term, the chambers can still agree.
    assert blocked.status == "pending" and blocked.steps[0].kind == Kind.REJECTED
    assert read(tmp_path, 20)[2].status == "rejected"
    assert isinstance(unreadable, Rejection) and unreadable.key == "text/400"


def test_a_law_is_never_signed_after_its_publication(api, tmp_path, monkeypatch):
    monkeypatch.setitem(BILLS[0]["verkuendung"][0], "ausfertigungsdatum", "2025-07-30")
    [signed] = [step for step in read(tmp_path)[0].steps if step.kind == Kind.ENACTED]
    assert signed.happened_on == date(2025, 7, 3)
    assert signed.detail == "La source écrit 30/07/2025, après la publication."


def test_the_key_is_only_sent_if_there_is_one(api, tmp_path, monkeypatch):
    read(tmp_path)
    assert api["keys"] == {None}
    monkeypatch.setenv(dip.KEY, "abc")
    read(tmp_path)
    assert api["keys"] == {None, "ApiKey abc"}
    api["status"] = 401
    with pytest.raises(DownloadError, match=dip.KEY):
        read(tmp_path)


def test_an_incomplete_answer_is_refused(api, tmp_path):
    api["count"] = 99
    with pytest.raises(DownloadError, match="out of 99"):
        read(tmp_path)


def test_the_documents_that_a_title_names():
    title = "Entwurf zur Verordnung (EU) 2024/2748 Drucksachen 21/ 321und 17/10818 Buchstabe a"
    assert find_documents(title) == [
        PAPER,
        "https://dserver.bundestag.de/btd/17/108/1710818.pdf",
    ]


@pytest.mark.django_db
def test_the_votes_are_linked_to_their_bill(api, site, world_loaded, monkeypatch):  # noqa: F811
    monkeypatch.setenv(dip.KEY, "abc")
    site["a.pdf"] = cover(1, "Gesetzentwurf Drucksachen 21/321 und 21/999")
    site["b.pdf"] = cover(2, "Änderungsantrag zu dem Gesetzentwurf Drucksache 21/330")
    call_command("run_pipeline", "bundestag")
    assert not Ballot.objects.filter(text__isnull=False).exists()
    call_command("run_pipeline", "bundestag-texts")  # The votes follow.
    current = Ballot.objects.filter(known_to=None)
    assert set(current.values_list("number", "text__code")) == {(1, "100"), (2, "100")}
    assert Text.objects.count() == 3
