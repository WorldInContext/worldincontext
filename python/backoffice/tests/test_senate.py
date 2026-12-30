"""The Senate of France, with invented senators, texts and ballots."""

import io
import zipfile
from datetime import UTC, date, datetime

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_parliament.models import Ballot, Chamber, Group, Sitting, Text, Vote

from worldincontext.providers.senat import SenatProvider

GROUPS = """\
% Requête : select "Matricule"
Matricule,Nom,Prénom,Code du groupe politique,Nom court du groupe politique,\
Date de début d'appartenance,Date de fin d'appartenance
1A,Exemple,Anne,UMP,Groupe d'aujourd'hui,2011-10-01 00:00:00.0,2020-09-30 00:00:00.0
1A,Exemple,Anne,UMP,Groupe d'aujourd'hui,2011-10-01 00:00:00.0,2020-09-30 00:00:00.0
2B,Modèle,Bruno,UMP,Groupe d'aujourd'hui,,2015-06-10 00:00:00.0
2B,Modèle,Bruno,AUCUN,Aucun groupe,2015-06-11 00:00:00.0,
3C,Essai,Chloé,NEUF,Groupe Neuf,2014-10-06 00:00:00.0,
4D,Ancien,Denis,NEUF,Groupe Neuf,2014-10-06 00:00:00.0,2014-12-01 00:00:00.0
"""
TEXTS = {
    "typloi (typloicod, typloilib, typloigen)": ["ppl \tproposition de loi   \tF"],
    "loi (loicod, motclef, loient, typloicod, signet, etaloicod, numero, objet, date_loi, "
    "loidatjo, url_jo, proaccdat, saisine_date, saisine_par, date_decision, deccoccod, "
    "deccocurl)": [
        "7   \t(ruralité)\tÉcoles\\nrurales  \tppl \tppl14-007\t04\t2015-9\t"
        '99 <h2><a href="x">Lire le billet de l\x92Espace presse</a></h2>\\r\\nAider :<br>- une '
        "école ;<ul><li>deux</li></ul>\t2015-07-20 00:00:00\t2015-07-21 00:00:00\t"
        "http://legifrance.example/9\t\\N\t2015-07-02 00:00:00\tau moins soixante sénateurs\t"
        "2015-07-16 00:00:00\t02\thttp://conseil.example/9",
        "8\t\\N\tJamais discutée\tppl\t\\N\t05" + "\t\\N" * 11,
    ],
    "typlec (typleccod, typlecord)": ["1\t1", "4\t100"],
    "deccoc (deccoccod, deccoclib)": ["02\tpartiellement conforme"],
    "lecture (lecidt, loicod, typleccod, leccom)": [
        "70  \t7  \t1\tPremière lecture",
        "71\t7\t4\tCommission mixte paritaire (accord)",
        "80\t8\t1\tPremière lecture",
    ],
    "lecass (lecassidt, lecidt, ordreass)": [
        "700   \t70   \t1",
        "701\t70\t2",
        "710\t71\t1",
        "800\t80\t1",
    ],
    "oritxt (oritxtcod, oritxtlib, oriordre, codass, oritxtlibfem, oritxtado)": [
        "1\tdéposé au Sénat\t0\tS\tdéposée au Sénat\tN",
        "11\tadopté par le Sénat\t1\tS\tadoptée par le Sénat\tO",
        "3\ttransmis à l'Assemblée\t0\tA\ttransmise à l'Assemblée\tN",
        "20\trejeté par l'Assemblée\t1\tA\trejetée par l'Assemblée\tN",
        "29\tde la commission\t2\tS\tde la commission\tO",
        "15\tretiré par son auteur\t1\tI\tretirée par son auteur\tN",
    ],
    "texte (oritxtcod, typtxtcod, typurl, lecassidt, texurl, txtoritxtdat)": [
        "3\t1\t0\t701\t\\N\t2015-06-12 00:00:00",
        "11\t1\tI\t700\ttas14-9.html\t2015-06-12 00:00:00",
        "1\t1\tI\t700\tppl14-007.html\t2014-10-09 00:00:00",
        "20\t1\tE\t701\thttp://assemblee.example/20#\t2015-06-20 00:00:00",
        "29\t1\t0\t710\t\\N\t2015-06-25 00:00:00",
        "1\t2\tI\t700\tmotion.html\t2014-10-10 00:00:00",
        "15\t1\t0\t800\t\\N\t2014-11-10 00:00:00",
    ],
    "corscr (sesann, corscrtxt)": ["2014\tMme Secret aurait souhaité voter contre"],
    "date_seance (code, lecidt, date_s, statut)": [
        "1\t700  \t2015-06-02 00:00:00\t\\N",
        "2\t700  \t2015-06-12 00:00:00\t\\N",
        "3\t700  \t2027-01-12 00:00:00\tEVENT",
        "4\t700  \t\\N\t\\N",
    ],
    "scr (sesann, scrnum, code, scrint, scrdat, scrpou, scrcon, scrvot, scrsuf, scrmaj)": [
        "2014\t9\t1\tsur l\x92article 1er\t2015-06-02 00:00:00\t2\t0\t3\t2\t2",
        "2014\t10\t2\tsur l'ensemble\t2015-06-12 00:00:00\t1\t1\t2\t2\t0",
    ],
    "votsen (sesann, scrnum, senmat, posvotcod, stavotidt)": [
        "2014\t9\t1A\t1\t0",
        "2014\t9\t2B\t1\t0",
        "2014\t9\t3C\t3\t0",
        "2014\t10\t1A\t1\t8",
        "2014\t10\t2B\t2\t0",
        "2014\t10\t3C\t4\t12",
        "2014\t11\t1A\t1\t0",
    ],
}
DEBATES = {
    "debats (datsea, numero, estcongres)": [
        "2015-06-02 00:00:00\t1\tN",
        "2015-07-03 00:00:00\t2\tO",
    ]
}


def dump(tables):
    file = io.BytesIO()
    lines = ["CREATE TABLE loi ();"]
    for table, rows in tables.items():
        lines += [f"COPY {table} FROM stdin;", *rows, "\\."]
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("base.sql", "\n".join(lines) + "\n")
    return file.getvalue()


@pytest.fixture
def senate(monkeypatch, tmp_path):
    archive = tmp_path / "cri.zip"
    report = REPORT.encode("latin-1", "xmlcharrefreplace")
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("index.html", "")
        files.writestr("cri/d20150602.xml", report)
        files.writestr("cri/d20150612.xml", "<cri:corps><p>Un.<p>Été.</cri:corps>")
        files.writestr("cri/d20150613.xml", report)  # Nobody else speaks of that day.
        files.writestr("cri/d20180101.xml", report)
    for module in ("senat", "senat_reports"):
        monkeypatch.setattr(
            f"worldincontext.providers.{module}.RemoteFile", lambda url: archive.open("rb")
        )

    def download(url, path, **options):
        files = {
            "dosleg.zip": lambda: dump(TEXTS),
            "debats.zip": lambda: dump(DEBATES),
            "ODSEN_HISTOGROUPES.csv": lambda: GROUPS.encode("cp1252"),
        }
        path.write_bytes(files[url.rpartition("/")[2]]())

    monkeypatch.setattr("worldincontext.providers.files.download", download)


def test_ballots_without_a_result_are_set_aside(senate, tmp_path):
    provider = SenatProvider()
    provider.fetch(provider.describe(), tmp_path / "data")
    facts = list(provider.read(tmp_path / "data"))
    assert [fact.key for fact in facts if isinstance(fact, Rejection)] == ["ballot/2014-11"]


@pytest.mark.django_db
def test_from_the_files_to_the_votes_of_each_senator(senate, world_loaded):
    call_command("run_pipeline", "senat")
    assert Issue.objects.get().key == "ballot/2014-11"
    assert Chamber.objects.get().name == "Sénat"

    text = Text.objects.get(code="7")
    assert (text.title, text.kind) == ("Écoles rurales (ruralité)", "Proposition de loi")
    assert text.url == "https://www.senat.fr/dossier-legislatif/ppl14-007.html"

    assert (text.status, text.law_number) == ("enacted", "2015-9")
    assert text.summary == "Aider :\n- une école ;\n- deux"
    assert text.document_url == "https://assemblee.example/20"  # The last one that is known.
    steps = text.steps.values_list("happened_on", "kind", "title", "body", "detail")
    rule = text.steps.get(kind="published").detail
    assert rule.startswith("Sauf si elle fixe une autre date")
    senate_, assembly, court = "Sénat", "Assemblée nationale", "Conseil constitutionnel"
    assert list(steps) == [
        (date(2014, 10, 9), "introduced", "Déposée au Sénat", senate_, ""),
        (date(2015, 6, 12), "adopted", "Adoptée par le Sénat", senate_, ""),
        (date(2015, 6, 12), "introduced", "Transmise à l'Assemblée", assembly, ""),
        (date(2015, 6, 20), "rejected", "Rejetée par l'Assemblée", assembly, ""),
        (date(2015, 6, 25), "committee", "Texte de la commission", "Commission mixte paritaire",
         ""),
        (date(2015, 7, 2), "review", "Saisine", court, "Au moins soixante sénateurs"),
        (date(2015, 7, 16), "review", "Décision", court, "Partiellement conforme"),
        (date(2015, 7, 20), "enacted", "Promulgation de la loi n° 2015-9",
         "Président de la République", ""),
        (date(2015, 7, 21), "published", "Publication au Journal officiel", "", rule),
    ]  # fmt: skip
    abandoned = Text.objects.get(code="8")
    assert (abandoned.status, abandoned.steps.get().kind) == ("lapsed", "withdrawn")

    held, recent, planned = Sitting.objects.order_by("starts_at")
    assert held.starts_at == datetime(2015, 6, 2, 10, tzinfo=UTC) and not held.time_known
    assert (held.status, planned.status) == ("confirmed", "planned")
    assert held.url == "https://www.senat.fr/seances/s201506/s20150602/st20150602000.html"
    assert recent.url.endswith("st20150612000.html") and planned.url == ""
    assert planned.agenda.get().text == text

    first, second = Ballot.objects.order_by("number")
    assert (first.title, first.outcome) == ("Sur l’article 1er", "adopted")
    assert (first.votes_for, first.votes_against, first.abstentions) == (2, 0, 1)
    assert (first.legislature.code, first.sitting, first.text) == ("2014", held, text)
    assert first.url == "https://www.senat.fr/scrutin-public/2014/scr2014-9.html"
    # As many for as against: it is not adopted. No majority is given either.
    assert (second.outcome, second.required) == ("rejected", None)

    fields = ("participant__name", "position", "group__name", "reason")
    former, latest = "Groupe Union pour un Mouvement Populaire", "Groupe Les Républicains"
    assert set(Vote.objects.filter(ballot=first).values_list(*fields)) == {
        ("Anne Exemple", "for", former, ""),
        ("Bruno Modèle", "for", former, ""),
        ("Chloé Essai", "abstention", "Groupe Neuf", ""),
    }
    assert set(Vote.objects.filter(ballot=second).values_list(*fields)) == {
        ("Anne Exemple", "for", latest, ""),
        ("Bruno Modèle", "against", None, ""),
        ("Chloé Essai", "not_voting", "Groupe Neuf", "Déport"),
    }
    results = first.group_results.values_list("group__name", "position", "members", "votes_for")
    assert set(results) == {(former, "for", 2, 2), ("Groupe Neuf", "abstention", 1, 0)}

    days = Group.objects.filter(code__startswith="2014").values_list("name", "starts_on", "ends_on")
    assert set(days) == {
        (former, date(2014, 10, 1), date(2015, 6, 2)),
        (latest, date(2015, 6, 3), date(2017, 10, 1)),
        ("Groupe Neuf", date(2014, 10, 6), date(2017, 10, 1)),
    }


REPORT = """<?xml version="1.0" encoding="ISO-8859-1"?>
<cri:cri xmlns:cri="http://senat.fr/schemas/thb/cri" xmlns="http://www.w3.org/1999/xhtml"><html>
<cri:sommaire><cri:tm3><p>Sommaire</p></cri:tm3></cri:sommaire>
<cri:corps><cri:tm1><p>compte rendu intégral</p></cri:tm1>
<cri:titreS1><p>Présidence de Mme Anne Exemple</p></cri:titreS1>
<cri:titreS1bdc><p>vice-présidente</p></cri:titreS1bdc>
<cri:numencadre><p>1</p></cri:numencadre>
<cri:pdl><cri:titreS1><p>Écoles <b>rurales</b></p></cri:titreS1>
<cri:titreS1bdc><p>Discussion d&#8217;une proposition de loi</p></cri:titreS1bdc>
<div><cri:intervenant mat="1A" nom="Anne EXEMPLE" civ="Mme" type="1"><p><span><cri:orateurnom>
<span>Mme&#160;</span><span>la présidente.</span></cri:orateurnom></span> Je mets aux voix.</p>
<table><tr><td>Pour</td><td>2</td></tr></table>
<cri:mentionarticle><p>Article 1er</p></cri:mentionarticle><p>. . . . .</p>
</cri:intervenant></div>
<cri:titreS1><p>PRÉSIDENCE DE M. Bruno Modèle</p></cri:titreS1>
<div><cri:intervenant mat="9Z" nom="Zoé D'ESSAI-DURAND" civ="Mme" type="2"><p><span>
<cri:orateurnom>Mme Zoé d'Essai-Durand, </cri:orateurnom></span><span><cri:orateurqualite>ministre.
</cri:orateurqualite></span> Un.</p><p>Deux.</p></cri:intervenant></div>
<div><cri:intervenant mat="" nom="" civ="" type=""><p><i>Très <br>bien !</p></cri:intervenant></div>
</cri:pdl>
<cri:titreS1><p>Ordre du jour</p></cri:titreS1><p>Demain.</p></cri:corps></html></cri:cri>"""


@pytest.mark.django_db
def test_the_reports_of_a_period(senate, world_loaded):
    call_command("run_pipeline", "senat", "senat-reports-2014")
    assert Issue.objects.get(key__startswith="report").reason == "Unknown sitting: 2015-06-13"
    held, recent = Sitting.objects.filter(speeches__isnull=False).distinct().order_by("code")
    assert (held.code, recent.code) == ("2015-06-02", "2015-06-12")
    assert list(recent.speeches.values_list("content", flat=True)) == ["Un.", "Été."]
    fields = ("speaker", "participant__name", "heading", "content")
    subject = "Écoles rurales"
    assert list(held.speeches.values_list(*fields)) == [
        ("", None, subject, "Discussion d’une proposition de loi"),
        ("Mme la présidente", "Anne Exemple", subject, "Je mets aux voix.\nPour 2"),
        ("Mme Zoé d'Essai-Durand, ministre", "Zoé D'Essai-Durand", f"{subject} · Article 1er",
         "Un.\nDeux."),
        ("", None, f"{subject} · Article 1er", "Très bien !"),
        ("", None, "Ordre du jour", "Demain."),
    ]  # fmt: skip
