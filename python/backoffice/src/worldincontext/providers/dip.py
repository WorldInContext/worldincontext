"""The bills of the German Bundestag and Bundesrat, from the information system that they share.

It gives each step, the official journal, and the days from which a law applies.
"""

import json
import os
import re
import zipfile
from collections import defaultdict
from datetime import date

import requests
from data_bridge import DataProvider, DownloadError, Rejection, SourceRefused
from django_parliament.loading import Step, TextFact
from django_parliament.models import Text, TextStep
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from .bundestag import CHAMBER, TERMS
from .files import write_archive
from .html_text import to_text

_API = "https://search.dip.bundestag.de/api/v1/"
#: The key to the API. A public one, that changes from time to time, is on its help page.
KEY = "DATA_BRIDGE_DIP_API_KEY"
_HELP = "https://dip.bundestag.de/über-dip/hilfe/api"
_BILLS, _STEPS = "vorgang", "vorgangsposition"
#: It fails now and then, and works right after.
_RETRY = Retry(total=5, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504))
_DOCUMENTS = "https://dserver.bundestag.de/btd/"
_BUNDESTAG, _BUNDESRAT, _GOVERNMENT = "Bundestag", "Bundesrat", "Bundesregierung"
_CONCILIATION = "Commission de conciliation"
Kind, Status = TextStep.Kind, Text.Status

_STATUSES = {
    "Abgelehnt": Status.REJECTED,
    "Einbringung abgelehnt": Status.REJECTED,
    "Zurückgezogen": Status.WITHDRAWN,
    "Erledigt durch Ablauf der Wahlperiode": Status.LAPSED,
    "Keine parlamentarische Behandlung": Status.LAPSED,
    # Settled in another way, such as by another text: none of the above.
    "Für erledigt erklärt": "",
    "Zusammengeführt mit... (siehe Vorgangsablauf)": "",
    "Abgeschlossen": "",
}
#: The chambers can still agree until the end of the term.
_REFUSED = "Bundesrat hat Zustimmung versagt"
#: The steps that only have one meaning, by chamber.
_SIMPLE = {
    ("BR", "Gesetzesantrag"): (Kind.INTRODUCED, "Dépôt au Bundesrat", _BUNDESRAT),
    ("BR", "Gesetzentwurf"): (Kind.INTRODUCED, "Projet transmis au Bundesrat", _BUNDESRAT),
    ("BT", "Gesetzentwurf"): (Kind.INTRODUCED, "Dépôt au Bundestag", _BUNDESTAG),
    ("BT", "Vermittlungsvorschlag"): (Kind.OTHER, "Proposition d'accord", _CONCILIATION),
    ("BR", "Einigungsvorschlag"): (Kind.OTHER, "Proposition d'accord", _CONCILIATION),
    ("BT", "Unterrichtung über Anrufung des Vermittlungsausschusses durch die BRg"): (
        Kind.OTHER, "Commission de conciliation saisie", "Gouvernement",
    ),
    ("BT", "Rücknahme der Vorlage"): (Kind.WITHDRAWN, "Retrait du texte", _BUNDESTAG),
    ("BR", "Rücknahme der Vorlage"): (Kind.WITHDRAWN, "Retrait du texte", _BUNDESRAT),
    ("BT", "Zurückverweisung an die Ausschüsse in 2./3. Beratung"): (
        Kind.OTHER, "Retour en commission", _BUNDESTAG,
    ),
}  # fmt: skip
#: The readings of the Bundestag: their name, and whether the text is adopted at the end.
_READINGS = {
    "1. Beratung": ("première lecture", False),
    "2. Beratung": ("deuxième lecture", False),
    "3. Beratung": ("troisième lecture", True),
    "2. Beratung und Schlussabstimmung": ("deuxième lecture, avec vote final", True),
    "Abstimmung über Vermittlungsvorschlag": ("vote sur la proposition d'accord", True),
    "Abstimmung über Einspruch des BR": ("vote contre l'opposition du Bundesrat", True),
}
#: What the Bundesrat decides, by the first words of its decision. The first one that fits counts.
_DECISIONS = {
    "Versagung der Zustimmung": (Kind.REJECTED, "Refus d'approuver la loi"),
    "Zustimmung": (Kind.ADOPTED, "Approbation"),
    "kein Antrag auf Einberufung": (Kind.OTHER, "Pas d'opposition à la loi"),
    "kein Einspruch": (Kind.OTHER, "Pas d'opposition à la loi"),
    "Einspruch": (Kind.REJECTED, "Opposition à la loi"),
    "Anrufung des Vermittlungsausschusses": (Kind.OTHER, "Commission de conciliation saisie"),
    "Stellungnahme: Ablehnung": (Kind.OTHER, "Avis défavorable"),
    "Stellungnahme": (Kind.OTHER, "Avis sur le projet"),
    "keine Einwendungen": (Kind.OTHER, "Avis sans objection"),
    "Ablehnung der": (Kind.REJECTED, "Refus de déposer le texte au Bundestag"),
    "Einbringung": (Kind.OTHER, "Décision de déposer le texte au Bundestag"),
    "erneute Einbringung": (Kind.OTHER, "Décision de déposer à nouveau le texte au Bundestag"),
    "Aus": (Kind.OTHER, "Renvoi en commission"),  # Ausschusszuweisung, with many typing errors
    "für erledigt erklärt": (Kind.OTHER, "Examen clos sans décision"),
}
_ADVICE = {
    "Annahme der Vorlage in Ausschussfassung": "d'adopter le texte, tel que modifié en commission",
    "Annahme der Vorlage": "d'adopter le texte",
    "Ablehnung der Vorlage": "de rejeter le texte",
    "Vorlage für erledigt erklären": "de déclarer le texte sans objet",
}
#: On a same day, the steps go in this order.
_ORDER = (
    "Gesetzesantrag", "Gesetzentwurf", "1. Durchgang", "1. Beratung", "Beschlussempfehlung",
    "Beschlussempfehlung und Bericht", "2. Beratung", "2. Beratung und Schlussabstimmung",
    "3. Beratung", "Vermittlungsvorschlag", "Einigungsvorschlag",
    "Abstimmung über Vermittlungsvorschlag",
)  # fmt: skip
_TALLY = re.compile(r"\b(\d+):(\d+):(\d+)\b")
_NUMBER = re.compile(r"\b(\d{2})/\s?(\d{1,5})(?!\d)")  # Some have a space, or miss one.


def find_documents(text):
    """The addresses of the documents of the Bundestag that a text names, such as 21/780."""
    return [
        f"{_DOCUMENTS}{term}/{int(number) // 100:03}/{term}{int(number):05}.pdf"
        for term, number in _NUMBER.findall(text)
    ]


class DipProvider(DataProvider):
    """The bills of one electoral term, in both chambers."""

    name = "dip"
    display_name = "DIP, Dokumentations- und Informationssystem"
    site_url = "https://dip.bundestag.de/"
    documentation_url = _HELP
    publisher = "Deutscher Bundestag und Bundesrat"
    license = "Conditions d'utilisation de DIP, source à citer"
    license_url = "https://dip.bundestag.de/über-dip/nutzungsbedingungen"
    dataset_url = _API
    required_settings = (KEY,)

    def __init__(self, term):
        self.term = term
        super().__init__(name=f"dip_{term}", display_name=f"DIP, {term}. Wahlperiode")
        self.dataset_version = str(term)
        self.citation = f"Deutscher Bundestag/Bundesrat – DIP, {term}. Wahlperiode"

    def fetch(self, dataset, path):
        with requests.Session() as session:
            session.mount("https://", HTTPAdapter(max_retries=_RETRY))
            if key := os.environ.get(KEY):
                session.headers["Authorization"] = f"ApiKey {key}"
            answers = {name: self._ask(session, dataset.url + name) for name in (_BILLS, _STEPS)}
        return write_archive(answers, path)

    def _ask(self, session, url):
        """All the pages of an answer. The last one gives the same cursor again."""
        query = {"f.vorgangstyp": "Gesetzgebung", "f.wahlperiode": self.term, "format": "json"}
        found, cursor = {}, None
        while True:
            try:
                answer = session.get(url, params=query | {"cursor": cursor}, timeout=60)
                if answer.status_code == 401:
                    raise SourceRefused(f"{url}: the key is missing or too old. Set {KEY}: {_HELP}")
                answer.raise_for_status()
                page = answer.json()
            except requests.RequestException as error:
                raise DownloadError(f"{url}: {error}") from error
            found |= {item["id"]: item for item in page["documents"]}
            if page["cursor"] == cursor or not page["documents"]:
                break
            cursor = page["cursor"]
        if not found or len(found) < page["numFound"]:
            raise DownloadError(f"{url}: {len(found)} answers out of {page['numFound']}.")
        items = [found[code] for code in sorted(found, key=int)]
        return json.dumps(items, ensure_ascii=False, sort_keys=True)

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            bills, steps = (json.loads(archive.read(name)) for name in (_BILLS, _STEPS))
        by_bill = defaultdict(list)
        for step in steps:
            by_bill[step["vorgang_id"]].append(step)
        for bill in bills:
            try:
                yield self._read_bill(bill, by_bill[bill["id"]])
            except (KeyError, ValueError) as error:
                yield Rejection(f"text/{bill['id']}", f"Unreadable: {error!r}")

    def _read_bill(self, bill, positions):
        positions.sort(key=_sort_key)
        steps = [step for position in positions for step in _read_position(position)]
        laws, others = [], []
        for item in bill.get("verkuendung", ()):
            (laws if item.get("einleitungstext") == "Gesetz" else others).append(item)
        law = laws[0] if laws else None
        files = [
            position["fundstelle"].get("pdf_url", "")
            for position in positions
            if (position["zuordnung"], position["vorgangsposition"]) == ("BT", "Gesetzentwurf")
        ]
        document = law.get("pdf_url") if law else None
        return TextFact(
            chamber=CHAMBER,
            code=bill["id"],
            title=" ".join(bill["titel"].removeprefix("...").split()),
            kind=_name_kind(bill.get("initiative", ())),
            opened_on=_read_day(positions[0]["datum"]) if positions else None,
            url=f"https://dip.bundestag.de/vorgang/_/{bill['id']}",
            status=Status.ENACTED if law else self._get_status(bill["beratungsstand"]),
            law_number=law["fundstelle"] if law else "",
            summary=to_text(bill.get("abstract", "")),
            document_url=document or (files[-1] if files else ""),
            steps=(*steps, *_read_law(bill, law, others)),
        )

    def _get_status(self, state):
        if self.term + 1 not in TERMS:
            return _STATUSES.get(state, Status.PENDING)
        return _STATUSES.get(state, Status.REJECTED if state == _REFUSED else "")


def _sort_key(position):
    name = position["vorgangsposition"]
    rank = _ORDER.index(name) if name in _ORDER else len(_ORDER)
    # A bill can go through both chambers on the same day: the vote of the Bundestag is first.
    return position["datum"], rank, position["zuordnung"] == "BR", int(position["id"])


def _read_position(position):
    """The steps of the main course, without the papers that go with them."""
    if not position["gang"] or position.get("abstract") == "Berichtigung":
        return
    chamber, name = position["zuordnung"], position["vorgangsposition"]
    paper = position["fundstelle"]
    day, url = _read_day(position["datum"]), paper.get("pdf_url", "")
    if found := _SIMPLE.get((chamber, name)):
        kind, title, body = found
        yield Step(day, title, kind, body, url=url)
    elif chamber == "BT" and name.startswith("Beschlussempfehlung"):
        body = ", ".join(paper.get("urheber", ()))[:200] or _BUNDESTAG
        detail = _read_advice(position.get("abstract", ""))
        yield Step(day, "Rapport de la commission", Kind.COMMITTEE, body, detail=detail, url=url)
    elif chamber == "BT" and name in _READINGS:
        yield from _read_reading(position, day, url)
    elif chamber == "BR":
        yield from _read_decision(position, day, url)


def _read_advice(text):
    advice = text.partition(";")[0].removeprefix("Empfehlung: ")
    if advice not in _ADVICE:
        return text
    return f"La commission propose {_ADVICE[advice]}."


def _read_reading(position, day, url):
    name, is_final = _READINGS[position["vorgangsposition"]]
    outcomes, details = set(), []
    for decision in position.get("beschlussfassung", ()):
        result = decision.get("beschlusstenor") or ""
        is_accepted = result.startswith(("Annahme", "Zustimmung"))
        tally = _read_tally(decision)
        if "nderungsantr" in result:  # A vote on an amendment. Most have no list of names.
            if tally:
                title = "Adoption d'un amendement" if is_accepted else "Rejet d'un amendement"
                documents = find_documents(decision.get("dokumentnummer") or "")
                document = documents[0] if documents else url
                yield Step(day, title, Kind.OTHER, _BUNDESTAG, detail=tally, url=document)
        elif "Entschließung" in result or "Geschäftsordnung" in result:
            continue
        elif is_accepted or result.startswith("Ablehnung"):
            outcomes.add(is_accepted)
            details.append(tally)
        elif result.startswith("Erklärung der Vorlage für erledigt"):
            details.append("Le texte est déclaré sans objet.")
        elif result == "Überweisung":
            details.append(_name_committee(position))
    title, kind = name[0].upper() + name[1:], Kind.OTHER
    if outcomes == {False}:
        title, kind = f"Rejet en {name}", Kind.REJECTED
    elif outcomes:  # A part can be refused: the rest goes on.
        title, kind = f"Adoption en {name}", Kind.ADOPTED if is_final else Kind.OTHER
    if name.startswith("vote"):
        title = name[0].upper() + name[1:]
    detail = " ".join(filter(None, dict.fromkeys(details)))
    yield Step(day, title, kind, _BUNDESTAG, detail=detail, url=url)


def _read_tally(decision):
    """The figures of a vote with a list of names, that is recorded apart."""
    found = _TALLY.search(decision.get("abstimm_ergebnis_bemerkung") or "")
    if not found or decision.get("abstimmungsart") != "Namentliche Abstimmung":
        return ""
    in_favour, against, abstentions = found.groups()
    word = "abstentions" if int(abstentions) > 1 else "abstention"
    return f"Vote nominatif : {in_favour} pour, {against} contre, {abstentions} {word}."


def _name_committee(position):
    names = [item["ausschuss"] for item in position.get("ueberweisung", ())
             if item.get("federfuehrung")]  # fmt: skip
    return f"Renvoi en commission : {', '.join(names)}." if names else "Renvoi en commission."


def _read_decision(position, day, url):
    for decision in position.get("beschlussfassung", ()):
        result = decision.get("beschlusstenor") or ""
        for start, (kind, title) in _DECISIONS.items():
            if result.startswith(start):
                changes = "nderungsvorschläge" in result
                detail = "Des changements sont proposés." if changes else ""
                yield Step(day, title, kind, _BUNDESRAT, detail=detail, url=url)
                break


def _read_law(bill, law, others):
    """What follows the votes: the official journal, then the days when the law applies."""
    if law:
        journal, url = law["fundstelle"], law.get("pdf_url", "")
        signed, published = (
            _read_day(law[name]) for name in ("ausfertigungsdatum", "verkuendungsdatum")
        )
        # A typing error of the source: a law is always signed before it is published.
        note = f"La source écrit {signed:%d/%m/%Y}, après la publication." * (signed > published)
        day = min(signed, published)
        yield Step(day, "Promulgation", Kind.ENACTED, "Président fédéral", detail=note)
        yield Step(published, f"Publication : {journal}", Kind.PUBLISHED, url=url)
    for item in others:
        is_correction = "Berichtigung" in item.get("einleitungstext", "")
        title = "Rectificatif" if is_correction else "Avis officiel"
        yield Step(
            _read_day(item["verkuendungsdatum"]),
            f"{title} : {item['fundstelle']}",
            Kind.OTHER,
            url=item.get("pdf_url", ""),
        )
    note = " ".join(to_text(bill.get("mitteilung", "")).split())
    for item in sorted(bill.get("inkrafttreten", ()), key=lambda item: item["datum"]):
        part = " ".join(item.get("erlaeuterung", "").split())
        title, details = "Entrée en vigueur", []
        if part == "im Übrigen":
            title += " du reste du texte"
        elif part:
            title += " d'une partie"
            details.append(f"Selon la source : {part}.")
        if note:  # Such as a part that waits for something else.
            details.append(f"Précision de la source : {note}")
            note = ""
        yield Step(_read_day(item["datum"]), title, Kind.IN_FORCE, detail=" ".join(details))


def _name_kind(authors):
    if _GOVERNMENT in authors:
        return "Projet de loi du gouvernement"
    names = ", ".join(re.sub(r"^(Fraktion|Gruppe) (der )?", "", author) for author in authors)
    return f"Proposition de loi ({names})"[:200] if names else "Proposition de loi"


def _read_day(text):
    return date.fromisoformat(text)
