"""The National Assembly of France, with invented members, texts and ballots."""

import json
import os
import subprocess
import zipfile
from datetime import UTC, date, datetime

import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import CommandError, call_command
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import CoverageRecord
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_organizationatlas.models import OrganizationAtlasAddress
from django_parliament.models import (
    Ballot,
    Chamber,
    Declaration,
    Group,
    Participant,
    Sitting,
    Speech,
    Text,
    Vote,
)
from django_temporal_core import PartialDate, TemporalRange
from django_temporal_core.models import Source

from worldincontext.providers import tricoteuses
from worldincontext.providers.assemblee import AssembleeProvider
from worldincontext.providers.wikidata_institutions import WikidataInstitutionsProvider


def body(code, kind, name, **more):
    dates = {"dateDebut": "2024-07-18", "dateFin": None}
    return f"json/organe/{code}.json", {
        "organe": {
            "uid": code, "codeType": kind, "libelle": name, "libelleAbrev": name[:3],
            "viMoDe": dates, "legislature": "17", "couleurAssociee": None, **more,
        }
    }  # fmt: skip


def seated(group, seat):
    """The mandates of a member of ``group``."""
    return {
        "mandat": [
            {"typeOrgane": "GP", "legislature": "17", "organes": {"organeRef": group}},
            {
                "typeOrgane": "ASSEMBLEE",
                "legislature": "17",
                "organes": {"organeRef": "PO1"},
                "mandature": {"placeHemicycle": seat},
            },
        ]
    }


def person(code, given, family, mandates=None):
    return f"json/acteur/{code}.json", {
        "acteur": {
            "mandats": mandates,
            "uid": {"#text": code},
            "etatCivil": {"ident": {"prenom": given, "nom": family}, "infoNaissance": {}},
        }
    }


PEOPLE = [
    body("PO1", "ASSEMBLEE", "Assemblée nationale de la 17ème législature"),
    body("PO10", "GP", "Groupe Un", couleurAssociee="#112233"),
    body("PO11", "GP", "Groupe Deux", couleurAssociee="bleu"),
    body("PO20", "COMPER", "Commission des essais", legislature=None),
    person("PA1", "Anne", "Exemple", seated("PO10", "20")),
    person("PA2", "Bruno", "Modèle", seated("PO11", "300")),
    person("PA3", "Chloé", "Essai", seated("PO10", None)),
]
TEXT = {
    "uid": "DLR17",
    "legislature": "17",
    "titreDossier": {"titre": "Loi  d'essai", "titreChemin": "loi_essai"},
    "procedureParlementaire": {"libelle": "Projet de loi ordinaire"},
    "actesLegislatifs": {
        "acteLegislatif": [
            {"dateActe": None, "actesLegislatifs": {"acteLegislatif": {"dateActe": "2025-02-03"}}},
            {"dateActe": "2025-03-01T00:00:00.000+01:00", "actesLegislatifs": None},
        ]
    },
}


def act(code, kind, day, *inner, **more):
    """A step of a text, that can hold others."""
    acts = {"acteLegislatif": list(inner) if len(inner) > 1 else inner[0]} if inner else None
    name = {"nomCanonique": more.pop("name", "")}
    day = day and f"{day}T00:00:00.000+01:00"
    return {
        "codeActe": code, "@xsi:type": f"{kind}_Type", "dateActe": day, "libelleActe": name,
        "actesLegislatifs": acts, **more,
    }  # fmt: skip


def decision(code, day, result):
    return act(code, "Decision", day, statutConclusion={"libelle": result})


LAW = {
    **TEXT,
    "uid": "DLR18",
    "titreDossier": {
        "titre": "Loi promulguée",
        "titreChemin": "loi_promulguee",
        "senatChemin": "http://www.senat.fr/dossier-legislatif/ppl24-1.html",
    },
    "actesLegislatifs": {
        "acteLegislatif": [
            act(
                "AN1",
                "Etape",
                None,
                act("AN1-DEPOT", "DepotInitiative", "2025-01-10"),
                act("AN1-COM", "Etape", None, act(
                    "AN1-COM-FOND", "Etape", None,
                    act("AN1-COM-FOND-REUNION", "DiscussionCommission", "2025-01-20"),
                    act("AN1-COM-FOND-RAPPORT", "DepotRapport", "2025-01-21"),
                )),
                decision("AN1-DEBATS-DEC", "2025-02-01", "rejeté"),
                name="deuxième lecture",
            ),
            act(
                "CMP",
                "Etape",
                None,
                decision("CMP-DEC", "2025-03-01", "Accord"),
                decision("CMP-DEBATS-SN-DEC", "2025-03-05", "considéré comme adopté"),
                name="Commission Mixte Paritaire",
            ),
            act(
                "CC",
                "Etape",
                None,
                act("CC-SAISIE-AN", "SaisineConseilConstit", "2025-03-06",
                    casSaisine={"libelle": "Premier Ministre"}),
                act("CC-CONCLUSION", "ConclusionEtapeCC", "2025-03-20",
                    statutConclusion={"libelle": "Conforme"}, urlConclusion="http://cc.example/1"),
                name="Conseil constitutionnel",
            ),
            act(
                "PROM", "Etape", None,
                act("PROM-PUB", "Promulgation", "2025-03-21", codeLoi="2025-7",
                    infoJO={"dateJO": "2025-03-22+01:00", "urlLegifrance": "http://jo.example/1"}),
            ),
        ]
    },
}  # fmt: skip


def meeting(code, kind, state="Confirmé", **more):
    return f"json/reunion/{code}.json", {
        "reunion": {
            "@xsi:type": kind, "uid": code, "timeStampDebut": "2025-03-04T15:00:00.000+01:00",
            "lieu": {"libelleLong": "Hémicycle"}, "cycleDeVie": {"etat": state},
            "organeReuniRef": "PO20", **more,
        }
    }  # fmt: skip


MEETINGS = [
    meeting(
        "RUANR5L17S2025IDS1",
        "seance_type",
        timeStampFin="2025-03-04T14:00:00.000+01:00",
        compteRenduRef="CRSANR5L17S2025O1N001",
        identifiants={"quantieme": "Première"},
        ODJ={
            "pointsODJ": {
                "pointODJ": [
                    {
                        "objet": "Discussion",
                        "cycleDeVie": {"etat": "Confirmé"},
                        "dossiersLegislatifsRefs": {"dossierRef": ["DLR17", "DLR18"]},
                    },
                    {"objet": "Retiré", "cycleDeVie": {"etat": "Supprimé"}},
                ]
            }
        },
    ),
    meeting(
        "RUANR5L17S2025IDC2",
        "reunionCommission_type",
        "Annulé",
        ODJ={"convocationODJ": {"item": "- Audition"}, "resumeODJ": None},
    ),
    meeting("RUANR5L17S2025IDF3", "reunionInitParlementaire_type", typeReunion="DEP"),
    meeting("RUSNR5L17S2025IDS4", "seance_type"),
    meeting("RUANR5L17S2025IDS5", "seance_type", "Autre"),
]


def group(code, counts, **voters):
    return {
        "organeRef": code,
        "nombreMembresGroupe": "2",
        "vote": {
            "positionMajoritaire": "pour",
            "decompteVoix": dict(
                zip(("pour", "contre", "abstentions"), map(str, counts), strict=True)
            ),
            "decompteNominatif": voters,
        },
    }


def ballot(number=1, mode="DecompteNominatif", **more):
    return {
        "uid": f"VTANR5L17V{number}", "numero": str(number), "legislature": "17",
        "seanceRef": "RUANR5L17S2025IDS1", "dateScrutin": "2025-03-04",
        "typeVote": {"libelleTypeVote": "scrutin public ordinaire"}, "sort": {"code": "adopté"},
        "titre": "l'ensemble du projet de loi d'essai.",
        "objet": {"dossierLegislatif": {"dossierRef": "DLR17"}},
        "modePublicationDesVotes": mode,
        "syntheseVote": {
            "nbrSuffragesRequis": "1",
            "decompte": {"pour": "1", "contre": "0", "abstentions": "0", "nonVotants": "1"},
        },
        "miseAuPoint": {
            "pours": {"votant": [None]},
            "contres": [None, {"votant": {"acteurRef": "PA1"}}],
            "abstentions": {"votant": [{"acteurRef": "PA3"}]},
            "dysfonctionnement": {"pour": {"votant": {"acteurRef": "PA9"}}},
        },
        "ventilationVotes": {
            "organe": {
                "groupes": {
                    "groupe": [
                        group(
                            "PO10",
                            (1, 0, 0),
                            pours={"votant": {"acteurRef": "PA1", "parDelegation": "true"}},
                            nonVotants="0",
                            contres=None,
                        ),
                        group(
                            "PO0",
                            (0, 0, 0),
                            nonVotants={
                                "votant": [{"acteurRef": "PA2", "causePositionVote": "PSE"}]
                            },
                        ),
                    ]
                }
            }
        },
        **more,
    }  # fmt: skip


REPORT = """<compteRendu xmlns="http://schemas.assemblee-nationale.fr/referentiel">
<seanceRef>RUANR5L17S2025IDS1</seanceRef><contenu><ouvertureSeance><paragraphe>
<orateurs/><texte><italique>(La séance est ouverte.)</italique></texte></paragraphe>
</ouvertureSeance><point><texte>Loi <italique>(suite)<br/></italique></texte><paragraphe>
<orateurs><orateur><nom>Mme Anne  Exemple</nom><id>1</id><qualite>rapporteure</qualite></orateur>
</orateurs><texte>Un<br/>deux n<exposant>o</exposant> 3.</texte></paragraphe>
<interExtraction><paragraphe><orateurs><orateur><nom>M. le ministre</nom><id>-12</id><qualite/>
</orateur></orateurs><texte>Dans<italique> Le Journal</italique>, non.</texte></paragraphe>
</interExtraction>
<paragraphe><orateurs/><texte/></paragraphe>
<paragraphe><orateurs/><texte>Fin.</texte></paragraphe></point></contenu></compteRendu>"""

#: The same one, as the copy has it: the paragraph that comes last is before the interruption.
REPORT_COPY = {
    "seanceRef": "RUANR5L17S2025IDS1",
    "contenu": {
        "point": {
            "texte": "Loi <italique>(suite)<br/></italique>",
            "paragraphe": [
                {
                    "orateurs": {
                        "orateur": {"nom": "Mme Anne  Exemple", "id": "1", "qualite": "rapporteure"}
                    },
                    "texte": {"_": "Un<br/>deux n<exposant>o</exposant> 3.", "stime": "9.5"},
                    "ordre_absolu_seance": "9",
                },
                {"orateurs": "", "texte": "Fin.", "ordre_absolu_seance": "11"},
            ],
            "interExtraction": {
                "paragraphe": {
                    "orateurs": {"orateur": {"nom": "M. le ministre", "id": "-12", "qualite": ""}},
                    "texte": {"_": "Dans<italique> Le Journal</italique>, non."},
                    "ordre_absolu_seance": "10",
                },
            },
            "ordre_absolu_seance": "8",
        },
        "ouvertureSeance": {
            "paragraphe": {
                "orateurs": "",
                "texte": "<italique>(La séance est ouverte.)</italique>",
                "ordre_absolu_seance": "2",
            },
            "ordre_absolu_seance": "1",
        },
    },
}


@pytest.fixture
def source(monkeypatch, tmp_path):
    """Answers with ``files``, by kind, instead of the site of the Assembly."""
    files = {
        "AMO30": dict(PEOPLE),
        "Dossiers": {"json/dossierParlementaire/DLR17.json": {"dossierParlementaire": TEXT}},
        "Agenda": dict(MEETINGS),
        "Scrutins": {"json/VTANR5L17V1.json": {"scrutin": ballot()}},
        "syseron": {"xml/compteRendu/CRSANR5L17S2025O1N001.xml": REPORT},
    }

    def download(url, path, **options):
        [found] = [content for name, content in files.items() if name in url]
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in found.items():
                archive.writestr(name, content if isinstance(content, str) else json.dumps(content))

    monkeypatch.setattr("worldincontext.providers.files.download", download)
    return files


def read(tmp_path, *kinds, legislature=17):
    provider = AssembleeProvider(*kinds, legislature=legislature)
    path = tmp_path / "data"
    provider.fetch(provider.describe(), path)
    return list(provider.read(path))


def test_the_agenda(source, tmp_path):
    committee, plenary, unknown = read(tmp_path, "sittings")
    assert (plenary.title, plenary.kind, plenary.status) == (
        "Première séance", "plenary", "confirmed",
    )  # fmt: skip
    assert plenary.starts_at == datetime(2025, 3, 4, 14, tzinfo=UTC)
    assert plenary.ends_at is None  # The source ends it before it starts.
    assert plenary.url.endswith("/17/comptes-rendus/seance/CRSANR5L17S2025O1N001")
    assert [tuple(item) for item in plenary.agenda] == [("Discussion", "DLR17")]
    assert (committee.title, committee.kind, committee.status) == (
        "Commission des essais", "committee", "cancelled",
    )  # fmt: skip
    assert [tuple(item) for item in committee.agenda] == [("Audition", "")]
    # The booking of a room and the sitting of the Senate are not there.
    assert isinstance(unknown, Rejection) and "Autre" in unknown.reason


def test_the_steps_of_a_law(source, tmp_path):
    source["Dossiers"]["json/dossierParlementaire/DLR18.json"] = {"dossierParlementaire": LAW}
    pending, law = read(tmp_path, "texts")
    assert (pending.status, pending.law_number, pending.steps) == ("", "", ())
    assert (law.status, law.law_number) == ("enacted", "2025-7")
    assert law.same_as == "https://www.senat.fr/dossier-legislatif/ppl24-1.html"
    assembly, court = "Assemblée nationale", "Conseil constitutionnel"
    reading, joint = "Deuxième lecture", "Commission Mixte Paritaire"
    steps = [(step.kind, step.title, step.body, step.stage, step.detail) for step in law.steps]
    assert steps[:-1] == [
        ("introduced", "Dépôt", assembly, reading, ""),
        ("committee", "Rapport de la commission", assembly, reading, ""),
        ("rejected", "Rejet", assembly, reading, "rejeté"),
        ("adopted", "Accord", "Commission mixte paritaire", joint, ""),
        ("adopted", "Adoption", "Sénat", joint, "considéré comme adopté"),
        ("review", "Saisine", court, "", "Premier Ministre"),
        ("review", "Décision", court, "", "Conforme"),
        ("enacted", "Promulgation de la loi n° 2025-7", "Président de la République", "", ""),
    ]  # fmt: skip
    assert law.steps[-2].happened_on == date(2025, 3, 21)
    assert law.steps[-1].kind == "published" and "lendemain" in law.steps[-1].detail
    assert law.steps[-1].url == "https://jo.example/1"


@pytest.mark.django_db
def test_a_law_that_the_senate_follows_too_is_the_same(source, world_loaded):
    call_command("run_pipeline", "assemblee-people")
    source["Dossiers"] = {"json/dossierParlementaire/DLR18.json": {"dossierParlementaire": LAW}}
    call_command("run_pipeline", "assemblee-texts")
    assert Text.objects.get().same_as is None  # The Senate is not there yet.
    chamber = Chamber.objects.create(code="senat", name="Sénat")
    followed = Text.objects.create(
        chamber=chamber,
        source=Source.objects.get(code="assemblee-texts"),
        code="1",
        title="Loi",
        url="https://www.senat.fr/dossier-legislatif/ppl24-1.html",
    )
    call_command("run_pipeline", "assemblee-texts")
    assert Text.objects.get(code="DLR18").same_as == followed


def test_before_2017_only_dissenters_are_named(source, tmp_path):
    """Everything was in one file then."""
    ballots = [
        ballot(mode="DecompteDissidentsPositionGroupe"),
        ballot(2, uid="VTCGR5L16V2"),
        ballot(
            3,
            sort={"code": "annulé"},
            typeVote={"codeTypeVote": "MOC", "libelleTypeVote": "motion"},
        ),
    ]
    source["Scrutins"] = {"Scrutins_XIV.json": {"scrutins": {"scrutin": ballots}}}
    source["Dossiers"] = {
        "Dossiers_XIV.json": {
            "export": {"dossiersLegislatifs": {"dossier": [{"dossierParlementaire": TEXT}]}}
        }
    }
    text, partial, congress, complete = read(tmp_path, "texts", "ballots", legislature=14)
    assert text.opened_on == date(2025, 2, 3)
    assert partial.detail == "dissenters"
    # Someone who is not named may have followed their group: nothing says they were away.
    assert [vote.person.code for vote in partial.votes] == ["PA1", "PA2"]
    # The source says that nobody voted there, and yet that the group was in favour.
    assert [(group.position, group.votes_for) for group in partial.groups] == [("for", 1), ("", 0)]
    assert "Congress" in congress.reason
    assert (complete.detail, complete.outcome) == ("full", "unknown")
    # Nobody counts those who are against a motion of no confidence.
    assert (partial.votes_against, complete.votes_against, complete.votes_for) == (0, None, 1)


@pytest.mark.django_db
def test_from_the_files_to_the_profile_of_france(source, world_loaded):
    france = Territory.objects.create()
    iso, _ = CodeScheme.objects.get_or_create(key="iso-3166-1-alpha-3")
    TerritoryCode.objects.create(
        source="ISO",
        territory=france,
        scheme=iso,
        code="FRA",
        valid=TemporalRange(date(1958, 10, 4), PartialDate.open()),
    )
    with pytest.raises(CommandError, match="Needs first|assemblee-ballots"):
        call_command("run_pipeline", "assemblee-ballots")  # People and groups come first.

    call_command("run_pipeline", "assemblee-people", "assemblee-ballots")
    # The seats are numbered from the right.
    assert dict(Group.objects.values_list("code", "place")) == {"PO10": 2, "PO11": 1}
    first = Ballot.objects.get()
    assert first.text is None and first.sitting is None
    call_command(
        "run_pipeline",
        "assemblee-texts",
        "assemblee-sittings",
        "assemblee-reports",
        "assemblee-ballots",
    )
    # What the ballot refers to is known now.
    current = Ballot.objects.current().get()
    assert current.record_id == first.record_id
    assert current.text.title == "Loi d'essai"
    assert current.sitting.title == "Première séance"
    assert current.title == "L'ensemble du projet de loi d'essai."
    assert current.url == "https://www.assemblee-nationale.fr/dyn/17/scrutins/1"
    # One group of the ballot is not published anywhere: its members are still there.
    assert [str(result.group) for result in current.group_results.all()] == ["Gro"]
    fields = ("participant__name", "position", "group__code", "by_proxy", "intended", "reason")
    assert set(current.votes.values_list(*fields)) == {
        ("Anne Exemple", "for", "PO10", True, "against", ""),
        ("Bruno Modèle", "not_voting", None, False, "", "Préside la séance"),
        ("Chloé Essai", "not_voting", None, False, "abstention", ""),
    }
    assert Issue.objects.get().reason.startswith("Unreadable")

    passages = Speech.objects.values_list("speaker", "participant__code", "heading", "content")
    assert list(passages) == [
        ("", None, "", "(La séance est ouverte.)"),
        ("Mme Anne Exemple, rapporteure", "PA1", "Loi (suite)", "Un\ndeux no 3."),
        ("M. le ministre", None, "Loi (suite)", "Dans Le Journal, non."),
        ("", None, "Loi (suite)", "Fin."),
    ]
    chamber = Chamber.objects.get()
    assert (chamber.place_kind, chamber.place_key) == ("territory", str(france.pk))
    days = CoverageRecord.objects.values_list("domain", "subject_key", "valid_from", "valid_to")
    assert set(days) == {("politics", str(france.pk), date(2025, 3, 4), None)}

    # Nothing changed at the source: nothing is written again.
    call_command("run_pipeline", "assemblee-ballots")
    assert Run.objects.filter(is_requested=True).latest("pk").unchanged == 1
    assert (Ballot.objects.count(), Vote.objects.count()) == (2, 6)
    assert (Sitting.objects.count(), Participant.objects.count()) == (2, 3)


@pytest.mark.django_db
def test_a_ballot_finds_its_text_on_the_agenda(source, world_loaded):
    """The source only names the text of the latest ballots."""
    texts = {
        "DLR17": "Confiance dans la vie d'essai",
        "DLR18": "Confiance dans la vie d'essai (loi organique)",
        "DLR19": "Projet de loi de finances",
        "DLR20": "Projet de loi de finances pour 2025",
        "DLR21": "Loi absente de l'ordre du jour",
    }
    source["Dossiers"] = {
        f"json/dossierParlementaire/{code}.json": {
            "dossierParlementaire": {
                **TEXT, "uid": code, "titreDossier": {"titre": title, "titreChemin": None},
            }
        }
        for code, title in texts.items()
    }  # fmt: skip
    agenda = [
        {
            "objet": "Discussion", "cycleDeVie": {"etat": "Confirmé"},
            "dossiersLegislatifsRefs": {"dossierRef": code},
        }
        for code in list(texts)[:-1]
    ]  # fmt: skip
    plenary = {"ODJ": {"pointsODJ": {"pointODJ": agenda}}}
    source["Agenda"] = dict([meeting("RUANR5L17S2025IDS1", "seance_type", **plenary)])
    titles = [
        "l'article 2 du projet de loi pour la confiance dans la vie d’essai (première lecture).",
        "l'ensemble du projet de loi organique pour la confiance dans la vie d'essai.",
        "l'amendement n° 3 au projet de loi de finances pour 2025.",
        "l'ensemble de la loi absente de l'ordre du jour.",
        "la motion de censure.",
    ]
    source["Scrutins"] = {
        f"json/VTANR5L17V{number}.json": {"scrutin": ballot(number, titre=title, objet=None)}
        for number, title in enumerate(titles, 1)
    }
    call_command("run_pipeline", "assemblee-people", "assemblee-texts")
    call_command("run_pipeline", "assemblee-sittings", "assemblee-ballots")
    found = Ballot.objects.order_by("number").values_list("text__code", flat=True)
    assert list(found) == ["DLR17", "DLR18", "DLR20", None, None]


@pytest.mark.django_db
@pytest.mark.parametrize("latest_first", [True, False])
def test_a_text_that_goes_on_keeps_its_latest_steps(
    source, world_loaded, monkeypatch, latest_first
):
    """The files of two legislatures have it: those of the latest one have more steps."""
    source["Agenda"], source["Scrutins"] = {"json/a.txt": ""}, {"json/a.txt": ""}
    acts = LAW["actesLegislatifs"]["acteLegislatif"]
    shorter = {**LAW, "actesLegislatifs": {"acteLegislatif": acts[:1]}}

    def load(code, text):
        texts = [text]
        if code == "assemblee-16":  # A source that loses most of its facts would be refused.
            texts += [{**TEXT, "uid": f"DLR16-{number}"} for number in range(10)]
        source["Dossiers"] = {
            f"json/dossierParlementaire/{item['uid']}.json": {"dossierParlementaire": item}
            for item in texts
        }
        call_command("run_pipeline", code)

    call_command("run_pipeline", "assemblee-people")
    runs = [("assemblee-16", shorter), ("assemblee-texts", LAW)]
    for code, text in reversed(runs) if latest_first else runs:
        load(code, text)
    load("assemblee-16", {**shorter, "legislature": "16"})  # Asked again, once it is taken over.
    text = Text.objects.get(code="DLR18")
    assert (text.source.code, text.law_number, text.steps.count()) == (
        "assemblee-texts",
        "2025-7",
        9,
    )
    assert not Issue.objects.exists()


@pytest.fixture
def copies(monkeypatch, tmp_path):
    """The repositories of the copy, each with its documents, on this computer."""
    site = tmp_path / "copies"

    def commit(name, files):
        folder = site / "assemblee-opendata" / f"{name}_opendata.git"
        for path, content in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(json.dumps(content))
        day = "2026-12-30T03:00:00+01:00"
        who = {"GIT_COMMITTER_DATE": day, "HOME": str(tmp_path)}
        for name in ("AUTHOR", "COMMITTER"):
            who |= {f"GIT_{name}_NAME": "Essai", f"GIT_{name}_EMAIL": "essai@example.org"}
        for command in (["init", "--quiet"], ["add", "."], ["commit", "--quiet", "-m", "Essai"]):
            subprocess.run(["git", "-C", folder, *command], check=True, env={**os.environ, **who})

    monkeypatch.setattr(tricoteuses, "_ADDRESS", site.as_uri())
    return commit


@pytest.mark.django_db
def test_a_copy_replaces_a_closed_site(copies, world_loaded, monkeypatch, tmp_path):
    def refuse(url, path, **options):
        raise DownloadError(f"{url}: closed")

    monkeypatch.setattr("worldincontext.providers.files.download", refuse)
    people = {name.replace("json/acteur", "acteurs").replace("json/organe", "organes"): content
              for name, content in PEOPLE}  # fmt: skip
    copies(
        "AMO30_tous_acteurs_tous_mandats_tous_organes_historique",
        {name: next(iter(content.values())) for name, content in people.items()},
    )
    copies("Scrutins_XVII", {"AN/R5/L17/VTANR5L17V1.json": ballot()})
    call_command("run_pipeline", "assemblee-people", "assemblee-ballots")
    assert Ballot.objects.get().votes.count() == 3
    run = Run.objects.get(pipeline__code="assemblee-ballots")
    assert "closed" in run.source_error
    assert run.pipeline.copied_on == date(2026, 12, 30)

    provider = AssembleeProvider("texts", legislature=17)
    with pytest.raises(DownloadError, match="git.tricoteuses.fr"):  # This one is not there.
        provider.find_fallback("fetch", provider.describe(), tmp_path / "data")


def test_the_copy_of_a_report_says_the_same(copies, source, tmp_path):
    copies("Comptes_Rendus_Seances_XVII", {"AN/R5/L17/CRSANR5L17S2025O1N001.json": REPORT_COPY})
    provider = AssembleeProvider("reports", legislature=17)
    path = tmp_path / "copy"
    assert provider.find_fallback("fetch", provider.describe(), path).day == date(2026, 12, 30)
    assert list(provider.read(path)) == read(tmp_path, "reports")
    former = AssembleeProvider("reports", legislature=16)  # There is no copy of these.
    assert former.find_fallback("fetch", former.describe(), path) is None


def declaration(family, given, filed="04/08/2024 21:07:53", office="depute", interests=""):
    return f"""<declaration><dateDepot>{filed}</dateDepot><uuid>{family}</uuid>{interests}<general>
<qualiteMandat><codTypeMandatFichier>{office}</codTypeMandatFichier></qualiteMandat><declarant>
<nom>{family}</nom><prenom>{given}</prenom><dateNaissance>01/02/1970</dateNaissance></declarant>
</general></declaration>"""


INTERESTS = """
<activProfConjointDto><items><items><nomConjoint>Secret</nomConjoint><employeurConjoint>Secret
</employeurConjoint></items></items></activProfConjointDto>
<activCollaborateursDto><items><items><nom>Secret</nom></items></items></activCollaborateursDto>
<participationDirigeantDto><items><items><commentaire>Secret</commentaire>
<nomSociete>Essai  SA</nomSociete><activite>Administratrice</activite><dateDebut>05/2022</dateDebut>
<dateFin/></items></items></participationDirigeantDto>
<participationFinanciereDto><items><items><nomSociete>SC
[Données non publiées]</nomSociete><evaluation>921</evaluation></items><items>
<nomSociete>Néant</nomSociete></items></items></participationFinanciereDto>"""
LINES = """\ufeffprenom;nom;type_mandat;qualite;type_document;date_publication;date_depot;nom_fichier;open_data;id_origine
Anne;EXEMPLE;depute;Députée d'essai;dia;2025-06-17;2024-08-04;a.pdf;a.xml;1
Anne;EXEMPLE;depute;Députée d'essai;dsp;2025-06-17;2024-08-04;p.pdf;p.xml;1
Bruno;MODÈLE-DUPONT;depute;Député d'essai;diam;;2024-08-04;b.pdf;b.xml;2
Chloé;ESSAI;senateur;Sénatrice d'essai;dia;2025-06-17;2024-08-04;c.pdf;c.xml;3C
"""  # noqa: E501


@pytest.mark.django_db
def test_only_the_public_role_of_a_declaration_is_read(source, world_loaded, monkeypatch):
    declarations = [
        declaration("Exemple", "Anne", interests=INTERESTS),
        declaration("BRUNO", "Modele Dupont"),  # Typed in the wrong boxes.
        declaration("Exemple", "Annette"),
        declaration("Essai", "Chloé", office="senateur"),
        declaration("Exemple", "Anne", office="maire"),
    ]
    contents = {
        "liste.csv": LINES,
        "declarations.xml": f"<declarations>{''.join(declarations)}</declarations>",
    }

    def fetch(url, path, **options):
        path.write_text(contents[url.rpartition("/")[2]], encoding="utf-8")

    call_command("run_pipeline", "assemblee-people")
    monkeypatch.setattr("worldincontext.providers.files.download", fetch)
    call_command("run_pipeline", "hatvp-declarations")
    anne, bruno, chloe = Declaration.objects.order_by("code")
    assert (anne.participant.name, anne.role) == ("Anne Exemple", "Députée d'essai")
    assert (anne.filed_on, anne.published_on) == (date(2024, 8, 4), date(2025, 6, 17))
    assert anne.url == "https://www.hatvp.fr/livraison/dossiers/a.pdf"
    fields = ("kind", "organization", "activity", "starts", "ends")
    assert list(anne.interests.values_list(*fields)) == [
        ("leadership", "Essai SA", "Administratrice", "2022-05", ""),
        ("shareholding", "SC", "", "", ""),
    ]
    assert (bruno.participant.name, bruno.published_on) == ("Bruno Modèle", None)
    assert (chloe.participant.scheme, chloe.participant.code) == ("senat", "3C")
    # Someone else with the same family name is never taken for her.
    assert Issue.objects.get().key == "Exemple"


def _statement(value, **qualifiers):
    def snak(value):
        return {"datavalue": {"value": value}}

    qualifiers = {name: [snak(value)] for name, value in qualifiers.items()}
    return {"mainsnak": snak(value), "rank": "normal", "qualifiers": qualifiers}


def _year(year):
    model = "http://www.wikidata.org/entity/Q1985727"
    return {"time": f"+{year}-00-00T00:00:00Z", "precision": 9, "calendarmodel": model}


@pytest.mark.django_db
def test_institutions_move_from_one_seat_to_the_next(tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    item = lambda name: {"id": name}  # noqa: E731
    place = {"P625": [_statement({"latitude": 50.7, "longitude": 7.1})]}
    entities = {
        "Q1": ("Bundestag", {
            "P31": [_statement(item("Q999")), _statement(item("Q35749"))],
            "P571": [_statement(_year(1949))],
            "P159": [
                _statement(item("Q10"), P580=_year(1949), P582=_year(1999)),
                _statement(item("Q11"), P580=_year(1999)),
            ],
            "P488": [_statement(item("Q666"))],  # Its chair: a person.
        }),
        "Q2": ("Presidency", {
            "P31": [_statement(item("Q30461"))],
            "P571": [_statement(_year(1848))],
            "P263": [_statement(item("Q12"))],
        }),
        "Q10": ("Bundeshaus", place), "Q11": ("Reichstag", place), "Q12": ("Palace", place),
        "Q35749": ("parliament", {}), "Q30461": ("president", {}),
    }  # fmt: skip

    def ask(session, **query):
        if query["action"] == "query":
            search = query["srsearch"]
            found = "Q1" if "P31=Q35749 " in search else "Q2" if "P263" in search else None
            return {"query": {"search": [{"title": found}] if found else []}}
        return {
            "entities": {
                key: {"labels": {"fr": {"value": entities[key][0]}}, "claims": entities[key][1]}
                for key in query["ids"].split("|")
            }
        }

    monkeypatch.setattr("worldincontext.providers.wikidata_companies.ask", ask)
    provider, path = WikidataInstitutionsProvider(), tmp_path / "found.json"
    provider.fetch(provider.describe(), path)
    assert "Q666" not in path.read_text()
    parliament, presidency = provider.read(path)
    assert [seat.place for seat in parliament.headquarters] == ["Bundeshaus", "Reichstag"]
    kinds = [said.label for said in parliament.said if said.property == "activity"]
    assert kinds == ["parliament"]
    assert [seat.place for seat in presidency.headquarters] == ["Palace"]

    call_command("run_pipeline", "wikidata-institutions")
    assert OrganizationAtlasAddress.objects.headquarters().count() == 3
    assert set(CoverageRecord.objects.values_list("domain", flat=True)) == {"institutions"}
