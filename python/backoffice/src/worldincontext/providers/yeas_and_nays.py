"""The votes of the Senate of the United States, as the Yeas & Nays project copies them.

The site of the Senate refuses some computers. This project reads the same files every hour, and
gives them to the public domain. It only has the current Congress.
"""

import json
import re
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree

import yaml

from .files import download, download_all, write_archive

SITE = "yeasandnaysdata.com"
_FILES = "https://raw.githubusercontent.com/rachelsprague/yeas-and-nays/main/data/out"
#: It names the senators by another identifier than the Senate. This file has both.
_MEMBERS = (
    "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-{}.yaml"
)


def copy_senate(congress, path, former=None, *, latest=0):
    """Write the votes of a Congress to ``path``, like the Senate gives them.

    Those of ``former``, an archive of the last time, are not asked again, except the ``latest``.
    Returns the day of the latest vote, or None if the copy has no vote of this Congress.
    """
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "file"
        download(f"{_FILES}/votes.json", file)
        votes = {
            f"{congress}-{vote['session']}-{vote['roll_number']}": vote
            for vote in json.loads(file.read_bytes())["votes"]
            if vote["chamber"] == "senate" and vote["congress"] == congress
        }
        if not votes:
            return None
        members = {}
        for name in ("historical", "current"):
            download(_MEMBERS.format(name), file)
            members |= _read_senators(file)
        by_day = sorted(votes, key=lambda name: (votes[name]["vote_date"], votes[name]["vote_id"]))
        known = set(former.namelist() if former else ()).intersection(by_day[: -latest or None])
        documents = {name: former.read(name) for name in sorted(known)}
        # One file for each vote has the choice of each senator.
        urls = {
            name: f"{_FILES}/votes/{votes[name]['vote_id']}.json"
            for name in by_day
            if name not in known
        }
        download_all(urls, file)
        with zipfile.ZipFile(file) as files:
            for name in urls:
                choices = json.loads(files.read(name))
                documents[name] = _write_vote(votes[name], choices, members)
    write_archive(dict(sorted(documents.items())), path)
    return max(date.fromisoformat(vote["vote_date"]) for vote in votes.values())


def _read_senators(file):
    people = yaml.load(file.read_bytes(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    return {person["id"]["bioguide"]: person for person in people if "lis" in person["id"]}


def _write_vote(vote, choices, members):
    """The elements of the official file that are read, and no other."""
    day = datetime.fromisoformat(vote["vote_date"])
    measure = vote["measure_number"] or vote["measure_label"] or ""
    root = ElementTree.Element("roll_call_vote")
    values = {
        "vote_date": f"{day:%B} {day.day}, {day.year}",
        # The Senate gives the question with the name of the text, and without it.
        "question": re.sub(rf"\s+{re.escape(measure)}$", "", vote["question"]),
        "vote_title": vote["vote_title"],
        "vote_document_text": vote["measure_title"],
        "majority_requirement": vote["majority_requirement"],
        "vote_result": vote["result"],
        "document/document_name": measure,
        "amendment/amendment_purpose": vote["amendment_purpose"],
        "count/yeas": vote["yea_count"],
        "count/nays": vote["nay_count"],
        "count/present": vote["present_count"],
    }
    for name, value in values.items():
        *above, last = name.split("/")
        parent = root
        for step in above:
            found = parent.find(step)
            parent = ElementTree.SubElement(parent, step) if found is None else found
        ElementTree.SubElement(parent, last).text = None if value is None else str(value)
    rows = ElementTree.SubElement(root, "members")
    for code, choice in choices["positions"].items():
        person = members[code]
        row = ElementTree.SubElement(rows, "member")
        for name, value in {
            "first_name": person["name"]["first"],
            "last_name": person["name"]["last"],
            "party": _party(person, vote["vote_date"]),
            "vote_cast": choice,
            "lis_member_id": person["id"]["lis"],
        }.items():
            ElementTree.SubElement(row, name).text = value
    return ElementTree.tostring(root, encoding="unicode")


def _party(person, day):
    """The first letter of the party of a senator on a day."""
    [term, *_] = [
        term for term in reversed(person["terms"]) if term["type"] == "sen" and term["start"] <= day
    ]
    for change in term.get("party_affiliations", ()):
        if change["start"] <= day <= change["end"]:
            return change["party"][0]
    return term["party"][0]
