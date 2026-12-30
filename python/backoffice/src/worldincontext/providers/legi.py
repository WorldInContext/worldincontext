"""The day from which each French law applies, from LEGI, the official database of the law."""

import hashlib
import json
import re
import tarfile
import tempfile
import zipfile
from datetime import date
from pathlib import Path

import requests
from data_bridge import DataProvider, DownloadError
from defusedxml import ElementTree
from django_parliament.loading import Step, StepsFact
from django_parliament.models import TextStep

from .files import download
from .senat import CHAMBER

_WHOLE = re.compile(r"Freemium_legi_global_(\d{8}-\d{6})\.tar\.gz")
_CHANGES = re.compile(r"LEGI_(\d{8}-\d{6})\.tar\.gz")
_LAWS = "laws.json"
_NO_DATE = (1980, 1, 1, 0, 0, 0)
#: More than the whole database, that grows slowly.
_LARGEST = 4 << 30
#: What the source writes when it gives no day. It writes 2222-02-22 for one still to be decided.
_NEVER = "2999-01-01"
_UNDECIDED = "2222-01-01"
#: For most of the older ones, the source only repeats the day of the publication.
_FIRST_LAWS = "2008-01-01"
_SOURCE = "D'après LEGI, la base officielle des textes en vigueur."


class LegiProvider(DataProvider):
    """The days of the laws, out of a database that has all the texts and their articles.

    The whole database is published once a year or so, and what changed each day after that.
    """

    name = "legi"
    display_name = "LEGI, dates d'application des lois"
    site_url = "https://www.legifrance.gouv.fr/"
    documentation_url = "https://www.data.gouv.fr/datasets/legi-codes-lois-et-reglements-consolides"
    publisher = "Direction de l'information légale et administrative (DILA)"
    license = "Licence Ouverte 2.0"
    license_url = "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
    dataset_url = "https://echanges.dila.gouv.fr/OPENDATA/LEGI/"
    dataset_version = "1"
    citation = "DILA, LEGI, dates d'entrée en vigueur"

    def fetch(self, dataset, path, former=None):
        """``former`` is the archive of the last time: only the changes since then are asked."""
        kept = json.loads(former.read(_LAWS)) if former else {"until": "", "laws": {}}
        whole, changes = self._list(dataset.url)
        if kept["until"] < whole[0]:  # Some changes may no longer be published.
            kept, changes = {"until": "", "laws": {}}, [whole, *changes]
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "file"
            for day, name in changes:
                if day > kept["until"]:
                    download(dataset.url + name, file, max_bytes=_LARGEST)
                    _read_changes(file, kept["laws"])
                    kept["until"] = day
        with zipfile.ZipFile(path, "w") as archive:
            text = json.dumps(kept, sort_keys=True)
            archive.writestr(zipfile.ZipInfo(_LAWS, _NO_DATE), text, zipfile.ZIP_DEFLATED)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _list(self, url):
        """The last whole database, and the changes that came after it, by day."""
        try:
            answer = requests.get(url, timeout=60)
            answer.raise_for_status()
        except requests.RequestException as error:
            raise DownloadError(f"{url}: {error}") from error
        whole = max(((m[1], m[0]) for m in _WHOLE.finditer(answer.text)), default=None)
        if whole is None:
            raise DownloadError(f"{url}: the whole database is not there.")
        changes = {(m[1], m[0]) for m in _CHANGES.finditer(answer.text)}
        return whole, sorted(change for change in changes if change[0] > whole[0])

    def read(self, path):
        with zipfile.ZipFile(path) as archive:
            laws = json.loads(archive.read(_LAWS))["laws"]
        for code, law in laws.items():
            if steps := _make_steps(code, law):
                yield StepsFact(chamber=CHAMBER, law_number=law["number"], steps=steps)


def _read_changes(file, laws):
    """Complete ``laws``: for each one, its first day and the one of each article."""
    with tarfile.open(file, "r|gz") as archive:
        for member in archive:
            is_article = "/article/" in member.name
            if not member.isfile() or not (is_article or "/texte/struct/" in member.name):
                continue
            content = archive.extractfile(member).read()
            # Hardly any of the million files is about a law.
            if b'nature="LOI' in content if is_article else b"<NATURE>LOI" in content:
                root = ElementTree.fromstring(content)
                (_read_article if is_article else _read_outline)(root, laws)


def _read_article(article, laws):
    """Its first version tells when it started, even if it was changed since then.

    One that was not in the law as published was added by another law: it is left out.
    """
    text = article.find("CONTEXTE/TEXTE")
    versions = article.findall("VERSIONS/VERSION/LIEN_ART")
    is_first = any(version.get("origine") == "JORF" for version in versions)
    if is_first and text.get("nature", "").startswith("LOI"):
        law = _get_law(laws, text.get("cid"), text.get("num"), text.get("date_publi"))
        if law is not None:
            number = article.findtext("META/META_SPEC/META_ARTICLE/NUM") or ""
            law["articles"][number] = min(version.get("debut") for version in versions)


def _read_outline(outline, laws):
    text = outline.find("META/META_SPEC/META_TEXTE_CHRONICLE")
    law = _get_law(
        laws, text.findtext("CID"), text.findtext("NUM"), text.findtext("DATE_PUBLI") or ""
    )
    if law is not None:
        days = [link.get("debut") for link in outline.iterfind("VERSIONS/VERSION/LIEN_TXT")]
        law["start"] = min(days, default=_NEVER)


def _get_law(laws, code, number, published):
    if number and _FIRST_LAWS <= published < _NEVER:
        return laws.setdefault(code, {"number": number, "start": _NEVER, "articles": {}})
    return None


def _make_steps(code, law):
    """The first day of the law, then those of its articles that start later."""
    days = {}
    silent = []
    for number, day in law["articles"].items():
        (days.setdefault(day, []) if day < _UNDECIDED else silent).append(number)
    # The day of the whole text can be the one of its last version: the articles know better.
    start = min(days, default=law["start"])
    if start >= _UNDECIDED:
        return ()
    days.pop(start, None)
    notes = [_SOURCE]
    if days:
        notes.append("Certains articles s'appliquent plus tard.")
    if silent:
        # In general, these only change other texts.
        notes.append(f"La source ne donne pas de date pour {_name(silent)}.")
    url = f"https://www.legifrance.gouv.fr/jorf/id/{code}"
    kind = TextStep.Kind.IN_FORCE
    first = Step(date.fromisoformat(start), "Entrée en vigueur", kind, detail=" ".join(notes))
    return (
        first._replace(url=url),
        *(
            Step(date.fromisoformat(day), f"Entrée en vigueur de {_name(numbers)}", kind, url=url)
            for day, numbers in sorted(days.items())
        ),
    )


def _name(numbers):
    """Such as: 1 article (3), or: 2 articles (3, 5)."""
    count = f"{len(numbers)} article{'s' if len(numbers) > 1 else ''}"
    ordered = sorted(numbers, key=lambda number: (not number.isdigit(), number.zfill(9)))
    return count if len(ordered) > 12 else f"{count} ({', '.join(ordered)})"
