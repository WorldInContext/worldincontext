"""The official reports of the sittings of the French Senate, since March 2004."""

import hashlib
import io
import re
import zipfile
from datetime import date
from html.parser import HTMLParser
from itertools import chain
from xml.etree.ElementTree import Element, SubElement

from data_bridge import DataProvider, Rejection, RemoteFile
from django_parliament.loading import Passage, Person, ReportFact

from .files import copy_members
from .senat import CHAMBER, REPORTS, SenatProvider, report_day

_CRI = "cri:"
#: The titles, and how deep they are: a title ends those that are as deep or deeper.
_TITLES = {"titres1": 1, "titres2": 2, "titres3": 3, "mentionarticle": 3}
_SPEAKER = {f"{_CRI}orateurnom", f"{_CRI}orateurqualite"}
#: A new chair is announced by a title, in the middle of a subject that goes on.
_CHAIR = re.compile(r"présidence d|vice-présidente?$", re.IGNORECASE)
#: The number of a point, and the title of the document.
_LEFT_OUT = {"numencadre", "tm1"}
_CAPITALS = re.compile(r"[A-ZÀ-ÖØ-Þ]{2,}")
#: Someone who speaks without being a senator, such as a minister.
_GUEST = "2"


class SenatReportsProvider(DataProvider):
    """The reports of the sittings from ``start`` to ``end``, included.

    They are all in one large archive. Only the ones of the period are downloaded.
    """

    name = "senat_reports"
    display_name = "Sénat, comptes rendus des débats"
    site_url = SenatProvider.site_url
    documentation_url = "https://data.senat.fr/les-comptes-rendus/"
    publisher = SenatProvider.publisher
    license = SenatProvider.license
    license_url = SenatProvider.license_url
    dataset_url = f"{SenatProvider.dataset_url}/{REPORTS}"

    def __init__(self, start, end=date.max):
        self.start, self.end = start, end
        super().__init__(
            name=f"senat_reports_{start.year}",
            display_name=f"Sénat, comptes rendus des débats depuis {start.year}",
        )
        self.dataset_version = str(start.year)
        self.citation = f"Sénat, comptes rendus intégraux, à partir de {start.year}"

    def fetch(self, dataset, path):
        with zipfile.ZipFile(io.BufferedReader(RemoteFile(dataset.url))) as archive:
            copy_members(archive, path, self._is_wanted)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _is_wanted(self, name):
        day = report_day(name)
        return day is not None and self.start <= date.fromisoformat(day) <= self.end

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                day = report_day(name)
                parser = _Parser()
                parser.feed(_decode(archive.read(name)))
                parser.close()
                body = next(parser.root.iter(f"{_CRI}corps"), ())
                if passages := tuple(_read_passages(body)):
                    yield ReportFact(chamber=CHAMBER, sitting=day, passages=passages)
                else:
                    yield Rejection(f"report/{day}", "Nothing to read.")


class _Parser(HTMLParser):
    """The tree of a report. Half of them are not valid XML: some tags are never closed.

    The names are in lower case, with their prefix.
    """

    _EMPTY = {"br", "col", "hr", "img", "link", "meta"}

    def __init__(self):
        super().__init__()
        self.root = Element("root")
        self.open = [self.root]

    def handle_starttag(self, tag, attributes):
        if tag == "p" and self.open[-1].tag != "td":  # A paragraph ends the one before.
            self.handle_endtag("p")
        element = SubElement(self.open[-1], tag, {name: value or "" for name, value in attributes})
        if tag not in self._EMPTY:
            self.open.append(element)

    def handle_startendtag(self, tag, attributes):
        SubElement(self.open[-1], tag, {name: value or "" for name, value in attributes})

    def handle_endtag(self, tag):
        """Close what is still open inside too, or do nothing if ``tag`` is not open."""
        for depth in range(len(self.open) - 1, 0, -1):
            if self.open[depth].tag == tag:
                del self.open[depth:]
                return

    def handle_data(self, data):
        element = self.open[-1]
        if len(element):
            element[-1].tail = (element[-1].tail or "") + data
        else:
            element.text = (element.text or "") + data


def _decode(content):
    """They all claim to be in ISO-8859-1, but many are in UTF-8."""
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("cp1252", "replace")


def _read_passages(body):
    """One passage per speech: the source marks each one, up to the next title."""
    titles, last, lines = {}, None, []
    for speech, level, text in _read_blocks(body, None):
        if lines and (level or speech is not last or speech is None):
            yield _passage(last, lines, titles)
            lines = []
        last = speech
        if level:
            titles = {depth: title for depth, title in titles.items() if depth < level}
            titles[level] = text
        else:
            lines.append(text)
    if lines:
        yield _passage(last, lines, titles)


def _read_blocks(element, speech):
    """Each paragraph, row or title in its order: who speaks, the depth of the title, the text."""
    for part in element:
        name = part.tag.removeprefix(_CRI)
        if name in _LEFT_OUT:
            continue
        if name in _TITLES or name in ("p", "tr"):
            level = _TITLES.get(name, 0)
            text = _get_text(part, skipped=_SPEAKER if speech is not None else ())
            if re.search(r"\w", text) and not (speech is None and _CHAIR.match(text)):
                yield speech, level, text
        else:
            yield from _read_blocks(part, part if name == "intervenant" else speech)


def _passage(speech, lines, titles):
    heading = " · ".join(title for _, title in sorted(titles.items()))
    content = "\n".join(lines)
    if speech is None:
        return Passage(content=content, speaker="", person=None, heading=heading)
    # As the report introduces them, such as « M. le président ».
    parts = (part for part in speech.iter() if part.tag in _SPEAKER)
    said = " ".join("".join(chain.from_iterable(map(_get_pieces, parts))).split())
    name = " ".join(filter(None, (speech.get("civ"), _name(speech))))
    code = (speech.get("mat") or "").upper()
    # The names of the senators are already known, and better written.
    known = speech.get("type") != _GUEST and not code.isdecimal()
    return Passage(
        content=content,
        speaker=(said or name).rstrip(" .,:"),
        person=Person(CHAMBER, code, "" if known else _name(speech)) if code else None,
        heading=heading,
    )


def _name(speech):
    """The source writes the family names in capitals."""
    name = " ".join((speech.get("nom") or "").split())
    return _CAPITALS.sub(lambda found: found[0].capitalize(), name)


def _get_text(element, skipped=()):
    return " ".join("".join(_get_pieces(element, skipped)).split())


def _get_pieces(element, skipped=()):
    yield element.text or ""
    for part in element:
        if part.tag not in skipped:
            yield from _get_pieces(part, skipped)
        # The cells of a row.
        yield " " if part.tag == "td" else ""
        yield part.tail or ""
