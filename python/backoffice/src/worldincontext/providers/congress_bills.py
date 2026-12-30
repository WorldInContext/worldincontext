"""The bills and resolutions of the Congress of the United States, with all their steps.

The Government Publishing Office publishes a file for each one, written by the Library of Congress.
"""

import re
import zipfile
from datetime import date
from io import BytesIO

from data_bridge import DataProvider, DownloadError, Rejection
from defusedxml import ElementTree
from django_parliament.loading import Step, TextFact
from django_parliament.models import Text, TextStep

from .files import download_all
from .html_text import to_text

HOUSE, SENATE = "us-house", "us-senate"
#: Each kind of text: how it is written, what it is, and the chamber where it starts.
_KINDS = {
    "hr": ("H.R.", "Proposition de loi", HOUSE),
    "s": ("S.", "Proposition de loi", SENATE),
    "hjres": ("H.J.Res.", "Résolution commune, qui peut devenir une loi", HOUSE),
    "sjres": ("S.J.Res.", "Résolution commune, qui peut devenir une loi", SENATE),
    "hconres": ("H.Con.Res.", "Résolution des deux chambres", HOUSE),
    "sconres": ("S.Con.Res.", "Résolution des deux chambres", SENATE),
    "hres": ("H.Res.", "Résolution de la Chambre", HOUSE),
    "sres": ("S.Res.", "Résolution du Sénat", SENATE),
}
_NAME = re.compile(rf"({'|'.join(_KINDS)})(\d+)")
_IN_HOUSE, _IN_SENATE = "Chambre des représentants", "Sénat"
#: The steps that the Library of Congress marks the same way for every text, by code. The actions
#: of the other sources tell the same ones again, or the details of the procedure.
_LIBRARY = "9"
_STEPS = {
    "1000": (TextStep.Kind.INTRODUCED, "Dépôt", _IN_HOUSE),
    "10000": (TextStep.Kind.INTRODUCED, "Dépôt", _IN_SENATE),
    "5000": (TextStep.Kind.COMMITTEE, "Rapport de la commission", _IN_HOUSE),
    "14000": (TextStep.Kind.COMMITTEE, "Rapport de la commission", _IN_SENATE),
    "5500": (TextStep.Kind.COMMITTEE, "Commission dessaisie", _IN_HOUSE),
    "14500": (TextStep.Kind.COMMITTEE, "Commission dessaisie", _IN_SENATE),
    "8000": (TextStep.Kind.ADOPTED, "Adoption", _IN_HOUSE),
    "17000": (TextStep.Kind.ADOPTED, "Adoption", _IN_SENATE),
    "9000": (TextStep.Kind.REJECTED, "Rejet", _IN_HOUSE),
    "18000": (TextStep.Kind.REJECTED, "Rejet", _IN_SENATE),
    "19500": (TextStep.Kind.OTHER, "Accord entre les deux chambres recherché", _IN_HOUSE),
    "20500": (TextStep.Kind.OTHER, "Accord entre les deux chambres recherché", _IN_SENATE),
    "28000": (TextStep.Kind.OTHER, "Transmission au président", ""),
    "31000": (TextStep.Kind.VETOED, "Veto du président", ""),
    "32000": (TextStep.Kind.ADOPTED, "Adoption malgré le veto", _IN_HOUSE),
    "34000": (TextStep.Kind.ADOPTED, "Adoption malgré le veto", _IN_SENATE),
    "33000": (TextStep.Kind.REJECTED, "Veto maintenu", _IN_HOUSE),
    "35000": (TextStep.Kind.REJECTED, "Veto maintenu", _IN_SENATE),
}
_BECAME_LAW = {"36000", "41000"}
# Hours are often missing: on a same day, these come after the votes, in this order.
_AFTER_VOTES = ["28000", "31000", "32000", "33000", "34000", "35000", *sorted(_BECAME_LAW)]
_IN_FORCE_RULE = "Sauf si elle fixe une autre date, une loi fédérale s'applique dès ce jour."
_PACKAGE = re.compile(r"/pkg/([^/]+)/")


def find_text(congress, name):
    """The chamber and the code of a text, from a name such as "H R 7" or "S.J.Res. 3"."""
    found = _NAME.fullmatch(re.sub(r"[\W_]", "", name or "").lower())
    if found is None:
        return "", ""
    kind, number = found.groups()
    return _KINDS[kind][2], f"{congress}-{kind}-{number}"


class CongressBillsProvider(DataProvider):
    """The texts of one Congress on which something happened after they were introduced.

    The others, nine out of ten, are left out.
    """

    name = "congress_bills"
    display_name = "Congress of the United States, bills"
    site_url = "https://www.congress.gov/"
    documentation_url = "https://github.com/usgpo/bill-status"
    publisher = "U.S. Government Publishing Office"
    license = "Domaine public"
    license_url = "https://www.usa.gov/government-copyright"
    dataset_url = "https://www.govinfo.gov/bulkdata/BILLSTATUS"

    def __init__(self, congress):
        self.congress = congress
        self.start = date(1787 + 2 * congress, 1, 3)
        self.end = self.start.replace(year=self.start.year + 2)
        super().__init__(
            name=f"congress_bills_{congress}",
            display_name=f"Congress of the United States, bills of the {congress}th Congress",
        )
        self.dataset_version = str(congress)
        self.citation = f"GovInfo, Bill Status, {congress}th Congress"

    def fetch(self, dataset, path):
        if date.today() < self.start:
            return download_all({}, path)
        urls = {
            kind: f"{dataset.url}/{self.congress}/{kind}/BILLSTATUS-{self.congress}-{kind}.zip"
            for kind in _KINDS
        }
        try:
            return download_all(urls, path)
        except DownloadError:
            # The files of a kind only exist after its first text.
            if date.today() >= self.start.replace(month=3):
                raise
            return download_all({}, path)

    def read(self, path):
        with zipfile.ZipFile(path) as files:
            for kind in files.namelist():
                with zipfile.ZipFile(BytesIO(files.read(kind))) as archive:
                    for name in archive.namelist():
                        if not name.endswith(".xml"):
                            continue
                        try:
                            text = self._read_text(ElementTree.fromstring(archive.read(name)))
                        except (ElementTree.ParseError, AttributeError, KeyError, ValueError) as e:
                            text = Rejection(f"text/{name}", f"Unreadable: {e!r}")
                        if text:
                            yield text

    def _read_text(self, document):
        bill = document.find("bill")
        kind, number = bill.findtext("type").lower(), bill.findtext("number")
        law = bill.find("laws/item")
        law_number = f"{law.findtext('type')} {law.findtext('number')}" if law is not None else ""
        steps = _read_steps(bill, law_number)
        kinds = {step.kind for step in steps}
        if kinds <= {TextStep.Kind.INTRODUCED}:
            return None
        written, name, chamber = _KINDS[kind]
        return TextFact(
            chamber=chamber,
            code=f"{self.congress}-{kind}-{number}",
            title=f"{written} {number} · {' '.join(bill.findtext('title').split())}",
            kind=name,
            opened_on=date.fromisoformat(bill.findtext("introducedDate")),
            url=bill.findtext("legislationUrl") or "",
            status=self._get_status(kind, steps, law_number),
            law_number=law_number,
            summary=_read_summary(bill),
            document_url=_find_document(bill),
            steps=steps,
        )

    def _get_status(self, kind, steps, law_number):
        if law_number:
            return Text.Status.ENACTED
        adopted = {step.body for step in steps if step.kind == TextStep.Kind.ADOPTED}
        # Only the last kinds of resolutions are over once they are adopted.
        needed = {"hres": 1, "sres": 1, "hconres": 2, "sconres": 2}.get(kind)
        if needed and len(adopted) >= needed:
            return Text.Status.ADOPTED
        return Text.Status.PENDING if date.today() < self.end else Text.Status.LAPSED


def _read_steps(bill, law_number):
    """Several rows can tell the same step."""
    steps = {}
    for action in bill.iterfind("actions/item"):
        if action.findtext("sourceSystem/code") != _LIBRARY:
            continue
        code, day = action.findtext("actionCode"), action.findtext("actionDate")
        if code in _BECAME_LAW and law_number:
            title = f"Promulgation : {law_number}"
            step = Step(
                date.fromisoformat(day), title, TextStep.Kind.ENACTED, detail=_IN_FORCE_RULE
            )
        elif code in _STEPS:
            kind, title, body = _STEPS[code]
            detail = " ".join((action.findtext("text") or "").split())
            step = Step(date.fromisoformat(day), title, kind, body, detail=detail)
        else:
            continue
        # The files start with the last action.
        late = _AFTER_VOTES.index(code) if code in _AFTER_VOTES else -1
        steps.setdefault(step, (day, late, action.findtext("actionTime") or "", -len(steps)))
    return tuple(sorted(steps, key=steps.get))


def _read_summary(bill):
    summaries = bill.findall("summaries/summary")
    if not summaries:
        return ""
    last = max(summaries, key=lambda summary: summary.findtext("actionDate") or "")
    return to_text(last.findtext("text") or "")


def _find_document(bill):
    """The page of the last version. The files give the address of its data."""
    for version in bill.iterfind("textVersions/item"):
        for url in version.iter("url"):
            if found := _PACKAGE.search(url.text or ""):
                package = found[1]
                return f"https://www.govinfo.gov/content/pkg/{package}/html/{package}.htm"
    return ""
