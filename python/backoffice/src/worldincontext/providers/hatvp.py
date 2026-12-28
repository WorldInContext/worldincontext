"""The interests that French officials declare, published by the authority that checks them.

Read on purpose: only the sections about the public role of the person who declares. Left out: the
work of their spouse, the names of their staff, their free comments, their identity, and the
declarations of assets.
"""

import csv
import io
import re
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date, datetime

from data_bridge import DataProvider, Rejection
from defusedxml import ElementTree
from django_parliament.loading import DeclarationFact, DeclaredInterest, Person
from django_parliament.models import Interest

from .assemblee import CHAMBER as ASSEMBLY
from .files import download_all
from .senat import CHAMBER as SENATE

_SITE = "https://www.hatvp.fr/livraison"
#: Who gives the identifiers of the people of each office, and how to write them. To follow
#: another office, add it here.
_OFFICES = {
    "depute": lambda code: Person(ASSEMBLY, f"PA{code}"),
    "senateur": lambda code: Person(SENATE, code),
}
#: Declarations of interests, and the same after a change. The others are about assets.
_DOCUMENTS = {"dia", "diam", "di", "dim"}
#: For each section that is read: its kind, then the fields of the organization and the activity.
_SECTIONS = {
    "activProfCinqDerniereDto": (Interest.Kind.EMPLOYMENT, "employeur", "description"),
    "activConsultantDto": (Interest.Kind.CONSULTING, "nomEmployeur", "description"),
    "participationDirigeantDto": (Interest.Kind.LEADERSHIP, "nomSociete", "activite"),
    "participationFinanciereDto": (Interest.Kind.SHAREHOLDING, "nomSociete", ""),
    "fonctionBenevoleDto": (Interest.Kind.VOLUNTEERING, "nomStructure", "descriptionActivite"),
    "mandatElectifDto": (Interest.Kind.OFFICE, "", "descriptionMandat"),
}
_HIDDEN = "[Données non publiées]"
#: What people write when they have nothing to declare.
_NOTHING = {"", "neant", "aucun", "aucune", "sansobjet", "rien", "non", "na"}


class HatvpProvider(DataProvider):
    """The declarations of interests of the members of the National Assembly and of the Senate."""

    name = "hatvp"
    display_name = "HATVP, déclarations d'intérêts"
    site_url = "https://www.hatvp.fr/"
    documentation_url = "https://www.hatvp.fr/open-data/"
    publisher = "Haute Autorité pour la transparence de la vie publique"
    license = "Licence Ouverte"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = _SITE
    citation = "HATVP, déclarations d'intérêts, telles que déclarées"

    def fetch(self, dataset, path):
        urls = {
            "list": f"{dataset.url}/opendata/liste.csv",
            "declarations": f"{dataset.url}/merge/declarations.xml",
        }
        return download_all(urls, path)

    def read(self, path):
        with zipfile.ZipFile(path) as files:
            with files.open("list") as file:
                published = _read_list(file)
            with files.open("declarations") as file:
                for _, element in ElementTree.iterparse(file):
                    if element.tag == "declaration":
                        office = element.findtext("general/qualiteMandat/codTypeMandatFichier")
                        if office in published:
                            yield _read_declaration(element, published[office])
                        element.clear()


def _read_list(file):
    """The published declarations by office and day: only this list identifies their authors."""
    published = defaultdict(lambda: defaultdict(list))
    for line in csv.DictReader(io.TextIOWrapper(file, "utf-8-sig"), delimiter=";"):
        if (
            line["type_mandat"] in _OFFICES
            and line["type_document"] in _DOCUMENTS
            and line["open_data"]
            and line["id_origine"]
        ):
            published[line["type_mandat"]][line["date_depot"]].append(line)
    return published


def _read_declaration(element, published):
    uuid = element.findtext("uuid")
    try:
        filed_on = datetime.strptime(element.findtext("dateDepot")[:10], "%d/%m/%Y").date()
        declarant = element.find("general/declarant")
        names = declarant.findtext("nom"), declarant.findtext("prenom")
        lines = [
            line
            for line in published[filed_on.isoformat()]
            if _is_same_person(names, (line["nom"], line["prenom"]))
        ]
        if len(lines) != 1:
            return Rejection(uuid, f"{len(lines)} persons of the list may have made it.")
        [line] = lines
        return DeclarationFact(
            person=_OFFICES[line["type_mandat"]](line["id_origine"]),
            code=line["open_data"].removesuffix(".xml"),
            role=line["qualite"][:300],
            filed_on=filed_on,
            published_on=date.fromisoformat(line["date_publication"])
            if line["date_publication"]
            else None,
            url=f"{_SITE}/dossiers/{line['nom_fichier']}" if line["nom_fichier"] else "",
            interests=tuple(_read_interests(element)),
        )
    except (AttributeError, TypeError, ValueError) as error:
        return Rejection(uuid, f"Unreadable: {error!r}")


def _is_same_person(names, others):
    """The same names, sometimes swapped, or the same given name and a part of a double name.

    On the same day only. In doubt, the declaration is set aside: it must never be given to
    someone else.
    """
    family, given = map(_simplify, names)
    other_family, other_given = map(_simplify, others)
    if (family, given) in ((other_family, other_given), (other_given, other_family)):
        return True
    shorter, longer = sorted((family, other_family), key=len)
    return bool(shorter) and given == other_given and shorter in longer


def _read_interests(declaration):
    for section, (kind, organization, activity) in _SECTIONS.items():
        for item in declaration.iterfind(f"{section}/items/items"):
            interest = DeclaredInterest(
                kind=kind,
                organization=_read_text(item, organization),
                activity=_read_text(item, activity),
                starts=_read_month(item, "dateDebut"),
                ends=_read_month(item, "dateFin"),
            )
            if interest.organization or (interest.activity and kind != Interest.Kind.SHAREHOLDING):
                yield interest


def _read_text(item, name):
    text = " ".join((item.findtext(name) or "").replace(_HIDDEN, " ").split()) if name else ""
    return "" if _simplify(text).lower() in _NOTHING else text


def _read_month(item, name):
    found = re.fullmatch(r"(\d{2})/(\d{4})", (item.findtext(name) or "").strip())
    return f"{found[2]}-{found[1]}" if found else ""


def _simplify(text):
    """Only the letters, without case nor accents."""
    letters = unicodedata.normalize("NFD", text or "").upper()
    return "".join(letter for letter in letters if "A" <= letter <= "Z")
