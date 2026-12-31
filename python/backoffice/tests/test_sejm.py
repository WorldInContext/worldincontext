"""The Sejm of Poland, with invented members and votes."""

import json
from datetime import date
from pathlib import Path

import pytest
from data_bridge import DownloadError
from django.conf import settings
from django.core.management import CommandError, call_command
from django_data_bridge.engine import keep_file
from django_data_bridge.models import Issue
from django_data_bridge.pipelines import get_pipeline
from django_parliament.models import Ballot, Group, Sitting

from worldincontext.providers import files, sejm


def cast(number, name, club, choice):
    first, last = name.split()
    return {"MP": number, "firstName": first, "lastName": last, "club": club, "vote": choice}


def vote(number, yes=2, no=1, abstain=0, needed=2, **values):
    return {
        "votingNumber": number, "date": "2023-11-14T10:00:00", "kind": "ELECTRONIC",
        "title": "Pkt. 2 Sprawozdanie  Komisji", "topic": "całość projektu.", "yes": yes, "no": no,
        "abstain": abstain, "majorityVotes": needed, "majorityType": "SIMPLE_MAJORITY",
        "links": [{"rel": "pdf", "href": f"https://api.sejm.gov.pl/{number}/pdf"}],
        "votes": [
            cast(1, "Anna Przykład", "AB", "YES"), cast(2, "Jan Inny", "AB", "YES"),
            cast(3, "Ewa Druga", "CD", "NO"), cast(4, "Adam Trzeci", None, "ABSENT"),
        ],
        **values,
    }  # fmt: skip


class Today(date):
    @classmethod
    def today(cls):
        return cls(2023, 11, 20)


@pytest.fixture
def site(monkeypatch):
    votes = {1: vote(1), 2: vote(2, yes=2, needed=231, majorityType="ABSOLUTE_MAJORITY")}
    asked = []

    def download(url, path, user_agent="", **options):
        asked.append(url)
        assert user_agent == "Test/1.0 (https://example.org)"
        name = url.partition("/term10/")[2]
        if name == "votings":
            content = [
                {"date": "2023-11-13", "proceeding": 1, "votingsNum": 1},
                {"date": "2023-11-14", "proceeding": 1, "votingsNum": len(votes) - 1},
            ]
        elif name == "proceedings":
            content = [
                {"number": 1, "dates": ["2023-11-13", "2023-11-14"],
                 "agenda": "<ol><li>\r\n<p><strong>Projekt</strong> ustawy</p></li></ol>"},
                {"number": 0, "dates": ["2023-11-14", "2023-11-29"], "title": "Planowane"},
            ]  # fmt: skip
        elif name == "clubs":
            content = [{"id": "AB", "name": "Klub AB"}]
        else:
            content = votes[int(name.rpartition("/")[2])]
        path.write_text(json.dumps(content), encoding="utf-8")

    monkeypatch.setenv(sejm.CONTACT, "Test/1.0 (https://example.org)")
    monkeypatch.setattr(files, "download", download)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(sejm, "date", Today)
    return votes, asked


@pytest.mark.django_db
def test_the_votes_and_the_sittings(site, world_loaded):
    votes, _ = site
    votes[3] = vote(3, kind="ON_LIST")
    votes[4] = vote(4, yes=0, no=0)  # Who is there.
    votes[5] = vote(5, votes=[cast(1, "Anna Przykład", "AB", "OTHER")])
    call_command("run_pipeline", "pl-sejm")
    assert [issue.key for issue in Issue.objects.all()] == ["ballot/1-5"]
    adopted, rejected = Ballot.objects.order_by("number")
    assert adopted.title == "Sprawozdanie Komisji · całość projektu"
    assert (adopted.outcome, adopted.required, adopted.kind) == ("adopted", 2, "")
    assert (rejected.outcome, rejected.kind) == ("rejected", "Majorité absolue")
    assert adopted.url == "https://api.sejm.gov.pl/1/pdf"
    fields = ("participant__code", "participant__name", "group__name", "position")
    assert set(adopted.votes.values_list(*fields)) == {
        ("10-1", "Anna Przykład", "Klub AB", "for"),
        ("10-2", "Jan Inny", "Klub AB", "for"),
        ("10-3", "Ewa Druga", "CD", "against"),  # This club no longer exists.
        ("10-4", "Adam Trzeci", None, "not_voting"),
    }
    assert Group.objects.count() == 2
    sittings = {sitting.code: sitting for sitting in Sitting.objects.all()}
    assert [(code, one.title, one.status) for code, one in sorted(sittings.items())] == [
        ("2023-11-13", "1re séance", "confirmed"),
        ("2023-11-14", "1re séance", "confirmed"),
        ("2023-11-29", "Séance publique", "planned"),
    ]
    assert adopted.sitting == sittings["2023-11-14"]
    assert not adopted.sitting.time_known
    assert [item.title for item in adopted.sitting.agenda.all()] == ["Projekt ustawy"]


@pytest.mark.django_db
def test_only_the_last_votes_are_asked_again(site, world_loaded, monkeypatch):
    votes, asked = site
    monkeypatch.setattr(sejm, "_LATEST", 1)
    call_command("run_pipeline", "pl-sejm")
    asked.clear()
    votes[3] = vote(3)
    call_command("run_pipeline", "pl-sejm")
    assert [url[-4:] for url in asked if "/votings/" in url] == ["/1/3"]
    assert Ballot.objects.count() == 3


@pytest.mark.django_db
def test_it_must_say_who_asks(site, world_loaded, monkeypatch):
    monkeypatch.delenv(sejm.CONTACT)
    with pytest.raises(CommandError):
        call_command("run_pipeline", "pl-sejm")
    assert site[1] == []


@pytest.mark.django_db
def test_an_interrupted_import_goes_on_from_where_it_stopped(site, world_loaded, monkeypatch):
    votes, asked = site
    votes[3] = vote(3)
    monkeypatch.setattr(sejm, "_LATEST", 1)
    download = files.download

    def close(url, path, **options):
        if url.endswith("/votings/1/3"):
            raise DownloadError("closed")
        download(url, path, **options)

    monkeypatch.setattr(files, "download", close)
    with pytest.raises(CommandError, match="closed"):
        call_command("run_pipeline", "pl-sejm")
    assert not Ballot.objects.exists()
    asked.clear()
    monkeypatch.setattr(files, "download", download)
    call_command("run_pipeline", "pl-sejm")
    assert [url[-4:] for url in asked if "/votings/" in url] == ["/1/3"]
    assert Ballot.objects.count() == 3
    assert not list(Path(settings.MEDIA_ROOT, "data-bridge-received").iterdir())


@pytest.mark.django_db
def test_a_copy_of_the_archive_spares_the_first_import(site, world_loaded, tmp_path, monkeypatch):
    votes, asked = site
    monkeypatch.setattr(sejm, "_LATEST", 1)
    provider = get_pipeline("pl-sejm").provider
    path = tmp_path / "copy"
    sha256 = provider.fetch(provider.describe(), path)
    keep_file(provider, provider.describe(), path, sha256, copied_on=Today(2023, 11, 19))
    votes[3] = vote(3)
    asked.clear()
    call_command("run_pipeline", "pl-sejm")
    assert [url[-4:] for url in asked if "/votings/" in url] == ["/1/3"]
    assert Ballot.objects.count() == 3
