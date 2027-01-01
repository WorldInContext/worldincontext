"""The people linked to France, from a small answer of the national library."""

import pytest
import requests
from django.core.management import call_command
from django_biographies.models import Person, Step
from django_data_coverage.models import SourceRule

from worldincontext.providers import bnf
from worldincontext.providers.bnf import BnfPeopleProvider

RECORD = "http://data.bnf.fr/ark:/12148/cb"
ART = "http://dewey.info/class/700/ http://dewey.info/class/800/ Art"
ANSWER = f"""record,family,given,birth,death,text,fields
{RECORD}11907966z,Hugo,Victor,1802-02-26,1885-05-22,Écrivain. - Homme politique,{ART}
{RECORD}123876480,Sarkozy,Nicolas,,,{"Avocat. - " * 60}Président,http://dewey.info/class/320/
"""


class Session(requests.Session):
    """The library does not answer the first time."""

    asked = 0

    def post(self, url, data, headers, timeout):
        Session.asked += 1
        if Session.asked == 1:
            raise requests.Timeout("too soon")
        response = requests.Response()
        response.status_code, response._content = 200, ANSWER.encode()
        return response


@pytest.fixture
def loaded(db, monkeypatch):
    def ask(self, session, query):
        if "wikibase:sitelinks" in query:
            return [{"item": "Q535"}, {"item": "Q329"}]
        # One is not the number of a record.
        return [
            {"item": "Q535", "number": "11907966z"},
            {"item": "Q329", "number": "123876480"},
            {"item": "Q329", "number": "> } DROP"},
        ]

    Session.asked = 0
    monkeypatch.setattr(BnfPeopleProvider, "_open", lambda self: Session())
    monkeypatch.setattr(BnfPeopleProvider, "_ask", ask)
    monkeypatch.setattr(bnf.time, "sleep", lambda seconds: None)
    call_command("run_pipeline", "bnf-people")


def test_the_records_of_the_library_are_linked_to_the_people(loaded):
    hugo = Person.objects.get(code="Q535")
    assert (hugo.name, hugo.born, hugo.died) == ("Victor Hugo", "1802", "1885")
    assert hugo.description == "Écrivain. Homme politique"
    assert hugo.domains == ["arts", "letters"]
    assert hugo.url == "https://data.bnf.fr/ark:/12148/cb11907966z"
    # The days are there, but the places have no coordinates.
    assert not Step.objects.exists()
    assert Session.asked == 2


def test_someone_alive_has_a_record_and_a_long_text_ends_with_a_sentence(loaded):
    alive = Person.objects.get(code="Q329")
    assert (alive.born, alive.valid_from_precision) == ("", "unknown")
    assert alive.domains == ["other"]
    assert len(alive.description) <= 300
    assert alive.description.endswith("Avocat")


def test_it_is_official_but_never_gives_the_name(loaded):
    rule = SourceRule.objects.get(dataset__code="bnf-people")
    assert (rule.subject_kind, rule.authority, rule.position) == ("person", "official", 1)
