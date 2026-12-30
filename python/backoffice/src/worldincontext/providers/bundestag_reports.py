"""The official reports of the debates of the Bundestag, since October 2017."""

import re
import zipfile

from data_bridge import DataProvider, Rejection
from defusedxml import ElementTree
from django_parliament.loading import Passage, Person, ReportFact

from .bundestag import CHAMBER, PAUSE, BundestagProvider, list_reports
from .files import download_all

#: So many reports are asked again each time, in case they were corrected.
_LATEST = 3
#: What the title of a subject starts with, such as « 22 a) ».
_NUMBER = re.compile(r"^(–\s*)?(ZP\s*)?(\d+\s+)?([a-z]\)\s*)?(–\s*)?")
#: The title of a subject.
_TITLES = ("T_NaS", "T_ZP_NaS", "T_fett")


class BundestagReportsProvider(DataProvider):
    """The reports of one electoral term, a file for each sitting."""

    name = "bundestag_reports"
    display_name = "Bundestag, Plenarprotokolle"
    site_url = BundestagProvider.documentation_url
    documentation_url = f"{BundestagProvider.documentation_url}#protokolle"
    publisher = BundestagProvider.publisher
    license = BundestagProvider.license
    license_url = BundestagProvider.license_url
    dataset_url = BundestagProvider.documentation_url

    def __init__(self, term):
        self.term = term
        super().__init__(
            name=f"bundestag_reports_{term}",
            display_name=f"Bundestag, Plenarprotokolle der {term}. Wahlperiode",
        )
        self.dataset_version = str(term)
        self.citation = f"Deutscher Bundestag, Plenarprotokolle, {term}. Wahlperiode"

    def fetch(self, dataset, path, former=None):
        """``former`` is the archive of the last time: only what may have changed is asked again."""
        urls = {url.rpartition("/blob/")[2]: url for _, _, url in list_reports(self.term)}
        fresh = list(urls)[:_LATEST]
        return download_all(urls, path, compress=True, pause=PAUSE, former=former, fresh=fresh)

    def read(self, path):
        with zipfile.ZipFile(path) as files:
            for name in files.namelist():
                try:
                    report = ElementTree.fromstring(files.read(name))
                    number = int(report.attrib["sitzung-nr"])
                    passages = tuple(_read_passages(report.find("sitzungsverlauf")))
                except (AttributeError, KeyError, TypeError, ValueError, SyntaxError) as error:
                    yield Rejection(f"report/{name}", f"Unreadable: {error!r}")
                    continue
                if passages:
                    code = f"{self.term}-{number}"
                    yield ReportFact(chamber=CHAMBER, sitting=code, passages=passages)
                else:
                    yield Rejection(f"report/{name}", "Nothing to read.")


def _read_passages(course):
    """One passage for each time that someone speaks about a subject, with the interruptions."""
    speaker, person, heading, lines = "", None, "", []
    for part in course:
        subject = _read_heading(part)
        if subject != heading:
            if lines:
                yield Passage("\n".join(lines), speaker, person, heading)
                lines = []
            heading = subject
        for element in _read_elements(part):
            member = element.find("redner")
            if element.tag == "name" or member is not None:  # Someone else speaks.
                if lines:
                    yield Passage("\n".join(lines), speaker, person, heading)
                    lines = []
                speaker = _get_text(element, skipped="redner").rstrip(" :")
                person = None if member is None else _read_person(member)
            elif text := _get_text(element, skipped="fussnote"):
                lines.append(text)
    if lines:
        yield Passage("\n".join(lines), speaker, person, heading)


def _read_heading(part):
    """The number of the subject and its title, as the chair reads it."""
    titles = (item for item in part.iterfind("p") if item.get("klasse") in _TITLES)
    title = _NUMBER.sub("", next(filter(None, map(_get_text, titles)), ""))
    return " · ".join(filter(None, (part.get("top-id"), title)))


def _read_elements(part):
    """The paragraphs, remarks and names of who speaks, in their order."""
    for element in part:
        if element.tag in ("p", "name", "kommentar"):
            kind = element.get("klasse") or ""
            # The votes of each member, which are elsewhere, and who is away and why: not read.
            if kind != "p" and not kind.startswith("AL_"):
                yield element
        else:
            yield from _read_elements(element)


def _read_person(member):
    """The same identifier as in the file of the members. Guests, such as ministers, have one."""
    names = (member.findtext(f"name/{tag}") for tag in ("vorname", "namenszusatz", "nachname"))
    return Person(CHAMBER, member.attrib["id"], " ".join(" ".join(filter(None, names)).split()))


def _get_text(element, skipped=""):
    return " ".join("".join(_get_pieces(element, skipped)).split())


def _get_pieces(element, skipped):
    yield element.text or ""
    for part in element:
        if part.tag != skipped:
            yield from _get_pieces(part, skipped)
        yield part.tail or ""
