"""The votes of the Senate of the United States, from those who copy them.

The site of the Senate refuses some computers. The Yeas & Nays project reads the same files every
hour, and gives them to the public domain, but it only has the current Congress. Voteview, of the
University of California, has them all, with a shorter title for each vote.
"""

import csv
import json
import re
import tempfile
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

import yaml

from .files import download, download_all, write_archive

YEAS_AND_NAYS, VOTEVIEW = "yeasandnaysdata.com", "voteview.com"
_FILES = "https://raw.githubusercontent.com/rachelsprague/yeas-and-nays/main/data/out"
_TABLES = "https://voteview.com/static/data/out/{0}/S{1}_{0}.csv"
#: Some were away, and agreed with someone of the other side that neither would vote, or only said
#: what they would have voted.
_CHOICES = {
    "1": "Yea", "2": "Yea", "3": "Yea", "4": "Nay", "5": "Nay", "6": "Nay",
    "7": "Present", "8": "Present", "9": "Not Voting",
}  # fmt: skip
#: How the Senate writes the kind of a text.
_KINDS = {
    "HR": "H.R.", "S": "S.", "HRES": "H.Res.", "SRES": "S.Res.", "HJRES": "H.J.Res.",
    "SJRES": "S.J.Res.", "HCONRES": "H.Con.Res.", "SCONRES": "S.Con.Res.", "PN": "PN",
}  # fmt: skip
#: They name the senators by another identifier than the Senate. This file has both.
_MEMBERS = (
    "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/legislators-{}.yaml"
)


def copy_yeas_and_nays(congress, path, former=None, *, latest=0):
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
        members = _get_senators(file)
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
                choices = json.loads(files.read(name))["positions"]
                documents[name] = _write_vote(_describe(votes[name]), choices, members)
    write_archive(dict(sorted(documents.items())), path)
    return max(date.fromisoformat(vote["vote_date"]) for vote in votes.values())


def copy_voteview(congress, path, former=None):
    """The same, from Voteview. What ``former`` has is kept: its titles can be better."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "file"
        votes, choices, people = (
            _read_table(name, congress, file) for name in ("rollcalls", "votes", "members")
        )
        members = _get_senators(file)
    # The position of the President is there too, and is not a vote.
    senators = {
        person["icpsr"]: person["bioguide_id"] for person in people if person["chamber"] == "Senate"
    }
    cast = {}
    for row in choices:
        # The other codes are for those who were not senators that day.
        if row["icpsr"] in senators and row["cast_code"] in _CHOICES:
            by_senator = cast.setdefault(row["rollnumber"], {})
            by_senator[senators[row["icpsr"]]] = _CHOICES[row["cast_code"]]
    documents = {
        f"{congress}-{vote['session']}-{vote['clerk_rollnumber']}": _write_vote(
            _describe_row(vote, cast[vote["rollnumber"]]), cast[vote["rollnumber"]], members
        )
        for vote in votes
    }
    if not documents:
        return None
    if former:
        documents |= {name: former.read(name) for name in former.namelist() if name in documents}
    write_archive(dict(sorted(documents.items())), path)
    return max(date.fromisoformat(vote["date"]) for vote in votes)


def _read_table(name, congress, file):
    download(_TABLES.format(name, congress), file)
    return list(csv.DictReader(file.read_text(encoding="utf-8").splitlines()))


def _get_senators(file):
    """By the identifier that the copies use."""
    people = []
    for name in ("historical", "current"):
        download(_MEMBERS.format(name), file)
        # The one written in C: the other takes a minute for these files.
        people += yaml.load(file.read_bytes(), Loader=yaml.CSafeLoader)
    return {person["id"]["bioguide"]: person for person in people if "lis" in person["id"]}


def _describe(vote):
    measure = vote["measure_number"] or vote["measure_label"] or ""
    return {
        "vote_date": vote["vote_date"],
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


def _describe_row(vote, choices):
    kind, number = re.fullmatch(r"([A-Z]*)(.*)", vote["bill_number"]).groups()
    return {
        "vote_date": vote["date"],
        "question": vote["vote_question"],
        "vote_title": " · ".join(filter(None, (vote["vote_question"], vote["vote_desc"]))),
        "majority_requirement": vote["majority_requirement"],
        "vote_result": vote["vote_result"],
        "document/document_name": f"{_KINDS.get(kind, kind)} {number}".strip(),
        "count/yeas": vote["yea_count"],
        "count/nays": vote["nay_count"],
        "count/present": Counter(choices.values())["Present"],
    }


def _write_vote(values, choices, members):
    """The elements of the official file that are read, and no other."""
    day = date.fromisoformat(values["vote_date"])
    root = ElementTree.Element("roll_call_vote")
    values = {**values, "vote_date": f"{day:%B} {day.day}, {day.year}"}
    for name, value in values.items():
        *above, last = name.split("/")
        parent = root
        for step in above:
            found = parent.find(step)
            parent = ElementTree.SubElement(parent, step) if found is None else found
        ElementTree.SubElement(parent, last).text = None if value is None else str(value)
    rows = ElementTree.SubElement(root, "members")
    for code, choice in choices.items():
        person = members[code]
        row = ElementTree.SubElement(rows, "member")
        for name, value in {
            "first_name": person["name"]["first"],
            "last_name": person["name"]["last"],
            "party": _party(person, day.isoformat()),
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
