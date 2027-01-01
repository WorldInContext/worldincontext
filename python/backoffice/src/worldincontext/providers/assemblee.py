"""The National Assembly of France, from the files it publishes every day.

Nothing private is read: these files also give the birth date and the addresses of the members.
"""

import json
import re
import tempfile
import zipfile
from collections import defaultdict
from datetime import date, datetime
from functools import cache
from io import BytesIO
from itertools import chain
from pathlib import Path
from statistics import median
from xml.etree.ElementTree import Element

from data_bridge import DataProvider, Rejection
from defusedxml import ElementTree
from django_parliament.loading import (
    BallotFact,
    CastVote,
    GroupCount,
    GroupFact,
    Item,
    LegislatureFact,
    Passage,
    Person,
    PersonFact,
    ReportFact,
    SittingFact,
    Step,
    TextFact,
)
from django_parliament.models import Ballot, Position, Sitting, Text, TextStep
from providerkit import Fallback

from . import french_laws, tricoteuses
from .files import download_all

#: The chamber, and who gives the identifiers of its members.
CHAMBER = "assemblee-nationale"
_SITE = "https://www.assemblee-nationale.fr/dyn"
_PEOPLE = (
    "17/amo/tous_acteurs_mandats_organes_xi_legislature/"
    "AMO30_tous_acteurs_tous_mandats_tous_organes_historique.json.zip"
)
#: Where each legislature publishes each kind of file. The names of the files changed twice.
#: The agenda of the 14th only has room bookings, and its debates are not published this way.
_FILES = {
    "texts": {
        14: "14/loi/dossiers_legislatifs/Dossiers_Legislatifs_XIV.json.zip",
        15: "15/loi/dossiers_legislatifs/Dossiers_Legislatifs_XV.json.zip",
        16: "16/loi/dossiers_legislatifs/Dossiers_Legislatifs.json.zip",
        17: "17/loi/dossiers_legislatifs/Dossiers_Legislatifs.json.zip",
    },
    "sittings": {
        15: "15/vp/reunions/Agenda_XV.json.zip",
        16: "16/vp/reunions/Agenda.json.zip",
        17: "17/vp/reunions/Agenda.json.zip",
    },
    "ballots": {
        14: "14/loi/scrutins/Scrutins_XIV.json.zip",
        15: "15/loi/scrutins/Scrutins_XV.json.zip",
        16: "16/loi/scrutins/Scrutins.json.zip",
        17: "17/loi/scrutins/Scrutins.json.zip",
    },
    "reports": {
        15: "15/vp/syceronbrut/syseron.xml.zip",
        16: "16/vp/syceronbrut/syseron.xml.zip",
        17: "17/vp/syceronbrut/syseron.xml.zip",
    },
}
#: The copies of these files, with the folders to read in each. There is one of the debates only for
#: the 17th legislature, and it is in another format: see ``_to_element()``.
_COPIES = {
    "people": (
        "AMO30_tous_acteurs_tous_mandats_tous_organes_historique",
        {"acteurs": "acteur", "organes": "organe"},
    ),
    "texts": ("Dossiers_Legislatifs_{}", {"dossiers": "dossierParlementaire"}),
    "sittings": ("Agenda_{}", {".": "reunion"}),
    "ballots": ("Scrutins_{}", {".": "scrutin"}),
    "reports": ("Comptes_Rendus_Seances_{}", {".": "compteRendu"}),
}
_ROMAN = {14: "XIV", 15: "XV", 16: "XVI", 17: "XVII"}
_TEXTS_14 = ("export", "dossiersLegislatifs", "dossier")
_XML = "{http://schemas.assemblee-nationale.fr/referentiel}"
_KINDS = {
    "seance_type": Sitting.Kind.PLENARY,
    "reunionCommission_type": Sitting.Kind.COMMITTEE,
    "reunionInitParlementaire_type": Sitting.Kind.OTHER,
}
#: Friendship and study groups. The other meetings of this kind are bookings of a room.
_OPEN_MEETINGS = {"GA", "GE", "GEVI"}
_STATUSES = {
    "Confirmé": Sitting.Status.CONFIRMED,
    "Eventuel": Sitting.Status.PLANNED,
    "Annulé": Sitting.Status.CANCELLED,
    "Supprimé": Sitting.Status.CANCELLED,
}
_OUTCOMES = {"adopté": Ballot.Outcome.ADOPTED, "rejeté": Ballot.Outcome.REJECTED}
#: The files write these words with or without an s.
_POSITIONS = {
    "pour": Position.FOR,
    "contre": Position.AGAINST,
    "abstention": Position.ABSTENTION,
    "nonVotant": Position.NOT_VOTING,
    "nonVotantsVolontaire": Position.NOT_VOTING,
}
_REASONS = {
    "MG": "Membre du Gouvernement",
    "PAN": "Préside l'Assemblée nationale",
    "PSE": "Préside la séance",
}
#: How the results of the decisions start. The others are kept in the words of the source.
_DECISIONS = (
    (re.compile("accord", re.I), TextStep.Kind.ADOPTED, "Accord"),
    (re.compile("désaccord", re.I), TextStep.Kind.REJECTED, "Désaccord"),
    (
        re.compile("(considérée? comme )?(adopt|modifi|définitive)", re.I),
        TextStep.Kind.ADOPTED,
        "Adoption",
    ),
    (re.compile("(considérée? comme )?rejet", re.I), TextStep.Kind.REJECTED, "Rejet"),
)
#: Who does each step, from the start of its code.
_BODIES = {
    "AN": "Assemblée nationale",
    "SN": "Sénat",
    "CMP": "Commission mixte paritaire",
    "CC": "Conseil constitutionnel",
}
#: The steps that are kept, by type, with their title. The others are meetings and appointments.
_STEPS = {
    "DepotInitiative_Type": (TextStep.Kind.INTRODUCED, "Dépôt"),
    "DepotInitiativeNavette_Type": (TextStep.Kind.INTRODUCED, "Transmission"),
    "DepotAvisConseilEtat_Type": (TextStep.Kind.OTHER, "Avis du Conseil d'État"),
    "ProcedureAccelere_Type": (TextStep.Kind.OTHER, "Procédure accélérée engagée"),
    "RetraitInitiative_Type": (TextStep.Kind.WITHDRAWN, "Retrait"),
    "DeclarationGouvernement_Type": (TextStep.Kind.OTHER, "Déclaration du Gouvernement"),
    "DepotMotionCensure_Type": (TextStep.Kind.OTHER, "Motion de censure déposée"),
    "DecisionMotionCensure_Type": (TextStep.Kind.OTHER, "Vote d'une motion de censure"),
    "SaisineConseilConstit_Type": (TextStep.Kind.REVIEW, "Saisine"),
    "ConclusionEtapeCC_Type": (TextStep.Kind.REVIEW, "Décision"),
    "Decision_Type": (TextStep.Kind.OTHER, "Décision"),
}


def copy_files(kind, legislature, path):
    """Write a copy of some files to ``path``, and return its day."""
    name, folders = _COPIES[kind]
    return tricoteuses.copy_repository(name.format(_ROMAN.get(legislature)), folders, path)


class AssembleeProvider(DataProvider):
    """Some kinds of facts about one legislature, or its people, bodies and groups.

    ``kinds`` are read in the order in which facts refer to each other.
    """

    name = "assemblee_nationale"
    display_name = "Assemblée nationale"
    site_url = "https://data.assemblee-nationale.fr/"
    documentation_url = "https://data.assemblee-nationale.fr/"
    publisher = "Assemblée nationale"
    license = "Licence Ouverte"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = "https://data.assemblee-nationale.fr/static/openData/repository"

    def __init__(self, *kinds, legislature=None):
        self.kinds, self.legislature = kinds, legislature
        about = f"{legislature}e législature" if legislature else "députés, organes et groupes"
        super().__init__(
            name="_".join(["assemblee_nationale", *kinds, str(legislature or "")]).rstrip("_"),
            display_name=f"Assemblée nationale, {about}",
        )
        self.dataset_version = about
        self.citation = f"Assemblée nationale, données ouvertes, {about}"

    def fetch(self, dataset, path):
        urls = {
            kind: f"{dataset.url}/{_FILES[kind][self.legislature] if kind in _FILES else _PEOPLE}"
            for kind in self._needed
        }
        return download_all(urls, path)

    def find_fallback(self, service_name, dataset, path):
        if "reports" in self.kinds and self.legislature != 17:
            return None
        days = {}
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(path, "w") as files:
            for kind in self._needed:
                file = Path(folder) / kind
                days[kind] = copy_files(kind, self.legislature, file)
                files.write(file, kind)
        return Fallback(path, origin=tricoteuses.SITE, day=min(days[kind] for kind in self.kinds))

    @property
    def _needed(self):
        # The agenda does not give the names of the committees.
        return dict.fromkeys([*self.kinds, *(["people"] if "sittings" in self.kinds else [])])

    def read(self, path):
        for kind in self.kinds:
            with _open(path, kind) as archive:
                if kind == "sittings":
                    with _open(path, "people") as people:
                        bodies = _read_json(people, "organe")
                        names = {body["uid"]: body["libelle"] for _, body in bodies}
                    yield from _each(self._read_sitting, _read_json(archive, "reunion"), names)
                else:
                    yield from getattr(self, f"_read_{kind}")(archive)

    # People

    def _read_people(self, archive):
        people, seats = [], defaultdict(list)
        for _, person in _read_json(archive, "acteur"):
            name = person["etatCivil"]["ident"]
            people.append(
                PersonFact(
                    scheme=CHAMBER,
                    code=person["uid"]["#text"],
                    name=f"{name['prenom']} {name['nom']}",
                )
            )
            for group, seat in _read_seats(person):
                seats[group].append(seat)
        bodies = [
            body
            for _, body in _read_json(archive, "organe")
            if body["codeType"] in ("ASSEMBLEE", "GP") and body["legislature"]
        ]
        places = _places(bodies, seats)
        for body in bodies:
            yield _read_body(body, places.get(body["uid"]))
        yield from people

    # Texts

    def _read_texts(self, archive):
        return _each(self._read_text, _read_json(archive, "dossierParlementaire", _TEXTS_14))

    def _read_text(self, text):
        legislature, path = text["legislature"], text["titreDossier"]["titreChemin"]
        days = [day for day in _find(text["actesLegislatifs"], "dateActe") if day]
        steps = tuple(_read_steps(text["actesLegislatifs"]))
        kinds = [step.kind for step in steps]
        law = next(filter(None, _find(text["actesLegislatifs"], "codeLoi")), "")
        kind = (text["procedureParlementaire"] or {}).get("libelle") or ""
        status = ""  # The source does not say which texts are abandoned.
        if law:
            status = Text.Status.ENACTED
        elif TextStep.Kind.WITHDRAWN in kinds:
            status = Text.Status.WITHDRAWN
        elif kind.startswith("Résolution") and kinds[-1:] == [TextStep.Kind.ADOPTED]:
            status = Text.Status.ADOPTED
        return TextFact(
            chamber=CHAMBER,
            code=text["uid"],
            title=_clean(text["titreDossier"]["titre"]),
            kind=kind,
            opened_on=min(map(_day, days), default=None),
            url=f"{_SITE}/{legislature}/dossiers/{path}" if path else "",
            status=status,
            law_number=law,
            same_as=_secure(text["titreDossier"].get("senatChemin")),
            steps=steps,
        )

    # Sittings

    def _read_sitting(self, meeting, names):
        code, kind = meeting["uid"], _KINDS[meeting["@xsi:type"]]
        # The sittings of the Senate and of the Congress are listed too.
        if not code.startswith(f"RUANR5L{self.legislature}"):
            return None
        if kind == Sitting.Kind.OTHER and meeting.get("typeReunion") not in _OPEN_MEETINGS:
            return None
        title = names.get(meeting["organeReuniRef"]) or ""
        report = meeting.get("compteRenduRef")
        if kind == Sitting.Kind.PLENARY:
            rank = (meeting.get("identifiants") or {}).get("quantieme")
            title = {None: "Séance publique", "Unique": "Séance unique"}.get(rank, f"{rank} séance")
        starts_at, ends_at = (
            datetime.fromisoformat(meeting[name]) if meeting.get(name) else None
            for name in ("timeStampDebut", "timeStampFin")
        )
        return SittingFact(
            chamber=CHAMBER,
            code=code,
            kind=kind,
            title=_clean(title),
            starts_at=starts_at,
            ends_at=ends_at if ends_at and ends_at > starts_at else None,
            status=_STATUSES[meeting["cycleDeVie"]["etat"]],
            room=((meeting.get("lieu") or {}).get("libelleLong") or "")[:300],
            url=f"{_SITE}/{self.legislature}/comptes-rendus/seance/{report}"
            if report and kind == Sitting.Kind.PLENARY
            else "",
            agenda=tuple(_read_agenda(meeting.get("ODJ") or {})),
        )

    # Ballots

    def _read_ballots(self, archive):
        ballots = _read_json(archive, single=("scrutins", "scrutin"))
        return _each(self._read_ballot, ballots, cache(Person), cache(CastVote))

    def _read_ballot(self, ballot, to_person, to_vote):
        code, number = ballot["uid"], int(ballot["numero"])
        if not code.startswith("VTANR"):
            return Rejection(f"ballot/{code}", "Held by another chamber, such as the Congress.")
        breakdown = ballot["ventilationVotes"]["organe"]["groupes"]["groupe"]
        intended = {
            voter["acteurRef"]: position
            for position, voter in _read_voters(ballot.get("miseAuPoint"))
        }
        # Before 2017, most ballots only name those who did not follow their group.
        complete = ballot["modePublicationDesVotes"] == "DecompteNominatif"
        # Only those in favour of a motion of no confidence are counted: the source writes 0 for
        # the others, which does not mean that nobody was against it.
        counted = [Position.FOR] if ballot["typeVote"].get("codeTypeVote") == "MOC" else None
        groups, votes = [], {}
        for group in _list(breakdown):
            results, reference = group["vote"], group["organeRef"]
            counts = _count(results.get("decompteVoix") or {}, counted)
            # The source gives a position even to a group of which nobody voted.
            position = _POSITIONS.get(results.get("positionMajoritaire"), "")
            groups.append(
                GroupCount(
                    group=reference,
                    position=position if counts.get(position) else "",
                    members=_number(group.get("nombreMembresGroupe")),
                    votes_for=counts.get(Position.FOR),
                    votes_against=counts.get(Position.AGAINST),
                    abstentions=counts.get(Position.ABSTENTION),
                )
            )
            for position, voter in _read_voters(results.get("decompteNominatif")):
                person = voter["acteurRef"]
                votes[person] = to_vote(
                    person=to_person(CHAMBER, person),
                    position=position,
                    group=reference,
                    by_proxy=voter.get("parDelegation") == "true",
                    intended=intended.get(person, ""),
                    reason=_REASONS.get(voter.get("causePositionVote"), ""),
                )
        if complete:  # Those who were away, and said later what they meant to vote.
            for person in intended.keys() - votes.keys():
                votes[person] = to_vote(
                    person=to_person(CHAMBER, person),
                    position=Position.NOT_VOTING,
                    intended=intended[person],
                )
        totals = _count(ballot["syntheseVote"]["decompte"], counted)
        title = _clean(ballot["titre"])
        return BallotFact(
            chamber=CHAMBER,
            legislature=str(ballot["legislature"]),
            code=code,
            number=number,
            held_on=_day(ballot["dateScrutin"]),
            title=title[:1].upper() + title[1:],
            kind=ballot["typeVote"]["libelleTypeVote"],
            outcome=_OUTCOMES.get(ballot["sort"]["code"], Ballot.Outcome.UNKNOWN),
            detail=Ballot.Detail.FULL if complete else Ballot.Detail.DISSENTERS,
            sitting=ballot.get("seanceRef") or "",
            text=((ballot.get("objet") or {}).get("dossierLegislatif") or {}).get("dossierRef")
            or "",
            votes_for=totals.get(Position.FOR),
            votes_against=totals.get(Position.AGAINST),
            abstentions=totals.get(Position.ABSTENTION),
            required=_number(ballot["syntheseVote"].get("nbrSuffragesRequis")),
            url=f"{_SITE}/{ballot['legislature']}/scrutins/{number}",
            groups=tuple(groups),
            votes=tuple(votes[person] for person in sorted(votes)),
        )

    # Reports

    def _read_reports(self, archive):
        for name in sorted(archive.namelist()):
            if name.endswith(".xml"):
                with archive.open(name) as file:
                    report = ElementTree.parse(file).getroot()
            elif name.endswith(".json"):  # A copy
                [(kind, copy)] = json.loads(archive.read(name)).items()
                report = _to_element(kind, copy)
            else:
                continue
            yield ReportFact(
                chamber=CHAMBER,
                sitting=report.findtext(f"{_XML}seanceRef"),
                passages=tuple(_read_passages(report.find(f"{_XML}contenu"), "")),
            )


def _open(path, kind):
    """One of the archives, in memory: going back inside a nested one would read it all again."""
    with zipfile.ZipFile(path) as files:
        return zipfile.ZipFile(BytesIO(files.read(kind)))


def _each(read, documents, *arguments):
    """What ``read`` makes of each document, or why it cannot be read."""
    for name, document in documents:
        try:
            fact = read(document, *arguments)
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            fact = Rejection(document.get("uid") or name, f"Unreadable: {error!r}")
        if fact:
            yield fact


def _read_json(archive, folder="", single=()):
    """The documents of ``folder``, one per file, or those that are all in one file.

    ``single`` is the way to them in the second case, which is that of the 14th legislature.
    """
    names = sorted(name for name in archive.namelist() if name.endswith(".json"))
    for name in names:
        if single and len(names) == 1:
            found = json.loads(archive.read(name))
            if single[0] in found:  # Not a legislature that only begins.
                for key in single:
                    found = found[key]
                for position, document in enumerate(found):
                    yield str(position), document.get(folder, document)
                return
        if f"/{folder}" in name:
            yield name, next(iter(json.loads(archive.read(name)).values()))


def _read_seats(person):
    """The seat of a member in the legislature of each of their groups, when it is published."""
    terms = _list((person.get("mandats") or {}).get("mandat"))
    seats = {
        term["legislature"]: (term.get("mandature") or {}).get("placeHemicycle")
        for term in terms
        if term["typeOrgane"] == "ASSEMBLEE"
    }
    for term in terms:
        seat = seats.get(term.get("legislature"))
        if term["typeOrgane"] == "GP" and seat and seat.isdecimal():
            yield term["organes"]["organeRef"], int(seat)


def _places(bodies, seats):
    """The rank of each group from left to right, as its members sit.

    The seats are numbered from the right. Those who belong to no group do not sit together.
    """
    places = {}
    for legislature in {body["legislature"] for body in bodies}:
        groups = [
            body["uid"]
            for body in bodies
            if body["codeType"] == "GP"
            and body["legislature"] == legislature
            and body["libelleAbrev"] != "NI"
            and body["uid"] in seats
        ]
        groups.sort(key=lambda group: (-median(seats[group]), group))
        places |= {group: rank for rank, group in enumerate(groups, 1)}
    return places


def _read_body(body, place=None):
    """A legislature, or a group of one."""
    legislature, dates = body["legislature"], body["viMoDe"]
    values = {
        "chamber": CHAMBER,
        "starts_on": dates["dateDebut"] and _day(dates["dateDebut"]),
        "ends_on": dates["dateFin"] and _day(dates["dateFin"]),
    }
    if body["codeType"] == "ASSEMBLEE":
        return LegislatureFact(code=legislature, name=f"{legislature}e législature", **values)
    color = body.get("couleurAssociee") or ""
    return GroupFact(
        legislature=legislature,
        code=body["uid"],
        name=body["libelle"],
        short_name=(body["libelleAbrev"] or "")[:50],
        color=color if re.fullmatch("#[0-9a-fA-F]{6}", color) else "",
        place=place,
        **values,
    )


def _read_agenda(agenda):
    """The points of a meeting or, without any, the lines of its summary or of its notice."""
    points = [
        Item(
            _clean(point["objet"]),
            next(iter(_list((point.get("dossiersLegislatifsRefs") or {}).get("dossierRef"))), ""),
        )
        for point in _list((agenda.get("pointsODJ") or {}).get("pointODJ"))
        if point.get("objet") and point["cycleDeVie"]["etat"] != "Supprimé"
    ]
    if points:
        return points
    for name in ("resumeODJ", "convocationODJ"):
        lines = [
            _clean(line).lstrip("- ")
            for line in _list((agenda.get(name) or {}).get("item"))
            if line
        ]
        if any(lines):
            return [Item(line) for line in lines if line]
    return []


def _read_steps(acts, stage=""):
    """The steps that matter, in their order. Each act can hold others."""
    found = []
    for act in _list((acts or {}).get("acteLegislatif")):
        code, kind = act.get("codeActe") or "", act.get("@xsi:type")
        # The first level is the stage, such as the first reading.
        name = stage or (act.get("libelleActe") or {}).get("nomCanonique") or ""
        if act.get("dateActe"):
            found += _read_step(act, code, kind, name)
        found += _read_steps(act.get("actesLegislatifs"), name)
    # Dates are only days: those of a same day keep the order of the source.
    return found if stage else sorted(found, key=lambda step: step.happened_on)


def _read_step(act, code, kind, stage):
    day = _day(act["dateActe"])
    if kind == "Promulgation_Type":
        yield french_laws.sign(day, act.get("codeLoi"))
        journal = act.get("infoJO") or {}
        if journal.get("dateJO"):
            yield french_laws.publish(
                _day(journal["dateJO"]), _secure(journal.get("urlLegifrance"))
            )
        return
    if code.endswith("COM-FOND-RAPPORT"):
        step, title = TextStep.Kind.COMMITTEE, "Rapport de la commission"
    elif kind in _STEPS:
        step, title = _STEPS[kind]
    else:
        return
    result = (act.get("statutConclusion") or act.get("decision") or {}).get("libelle") or ""
    if kind == "Decision_Type":
        found = (kept for pattern, *kept in _DECISIONS if pattern.match(result))
        step, title = next(found, (step, title))
    case = (act.get("casSaisine") or {}).get("libelle") or ""
    # Each chamber votes on what the joint committee proposes.
    actor = re.match(r"CMP-DEBATS-(?=AN|SN)|", code).end()
    body = next((name for key, name in _BODIES.items() if code.startswith(key, actor)), "")
    stage = _clean(stage)
    yield Step(
        day,
        title,
        step,
        body,
        "" if stage == body else stage[:1].upper() + stage[1:],
        "" if result == title else _clean(result or case),
        _secure(act.get("urlConclusion")),
    )


def _count(counts, counted):
    """Numbers of votes, by position: only those that are ``counted``, if it is given."""
    found = {}
    for name, number in counts.items():
        position = _POSITIONS.get(name.rstrip("s"))
        if position and number is not None and position in (counted or [position]):
            found[position] = int(number)
    return found


def _read_voters(positions):
    for name, voters in (positions or {}).items():
        position = _POSITIONS.get(name.rstrip("s"))
        if position:
            for some in _list(voters):
                # Nobody is written as null, "0", or an empty list of voters.
                for voter in _list(some.get("votant")) if isinstance(some, dict) else ():
                    if voter:
                        yield position, voter


def _to_element(name, value):
    """The element of an official report that became ``value`` in the JSON copy.

    The copy groups the children by name, so they are put back in the order of the sitting. Its
    texts still have their tags.
    """
    if name == "texte":
        text = value["_"] if isinstance(value, dict) else value
        return ElementTree.fromstring(f"<texte xmlns='{_XML[1:-1]}'>{text}</texte>")
    element = Element(f"{_XML}{name}")
    if isinstance(value, dict):
        parts = ((key, part) for key, parts in value.items() for part in _list(parts) if part)
        element.extend(sorted((_to_element(*part) for part in parts), key=_rank))
    else:
        element.text = value
    return element


def _rank(element):
    """The place of an element in the sitting: its own, or that of the first one inside."""
    return int(element.findtext(f".//{_XML}ordre_absolu_seance") or 0)


def _read_passages(element, heading):
    for part in element:
        if part.tag == f"{_XML}paragraphe":
            content = _get_text(part.find(f"{_XML}texte"))
            if not content:
                continue
            speaker = part.find(f"{_XML}orateurs/{_XML}orateur")
            person, name = None, ""
            if speaker is not None:
                names = (
                    _clean(speaker.findtext(f"{_XML}{tag}") or "") for tag in ("nom", "qualite")
                )
                name = ", ".join(filter(None, names))
                code = speaker.findtext(f"{_XML}id") or ""
                if code.isdecimal() and int(code):  # Negative for someone who is not a member.
                    person = Person(CHAMBER, f"PA{code}")
            yield Passage(content=content, speaker=name, person=person, heading=heading)
        else:
            title = part.find(f"{_XML}texte") if part.tag == f"{_XML}point" else None
            yield from _read_passages(part, _get_text(title) or heading)


def _get_text(element):
    """The text of an element, with its line breaks and without its styles."""
    if element is None:
        return ""
    lines = (_clean(line) for line in "".join(_get_pieces(element)).split("\n"))
    return "\n".join(filter(None, lines))


def _get_pieces(element):
    yield element.text or ""
    for part in element:
        if part.tag == f"{_XML}br":
            yield "\n"
        else:
            yield from _get_pieces(part)
        yield part.tail or ""


def _find(value, name):
    """Every value called ``name``, however deep."""
    if isinstance(value, dict):
        if name in value:
            yield value[name]
        yield from chain.from_iterable(_find(inner, name) for inner in value.values())
    elif isinstance(value, list):
        yield from chain.from_iterable(_find(inner, name) for inner in value)


def _list(value):
    """An element that is repeated is a list, but not when there is only one."""
    return [] if value is None else value if isinstance(value, list) else [value]


def _secure(url):
    return re.sub("^http:", "https:", url or "")


def _clean(text):
    return " ".join(text.split())


def _day(text):
    return date.fromisoformat(text[:10])


def _number(text):
    return None if text is None else int(text)
