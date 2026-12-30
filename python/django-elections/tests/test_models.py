import pytest
from ballot.data import load_elections
from django.core.exceptions import ValidationError
from django.core.management import call_command

from django_elections.models import Affiliation, Election, Result
from django_elections.votes import problem

VOTE = {"choice": "1", "votes": 2}


@pytest.mark.parametrize(
    ("votes", "reason"),
    [
        ({}, "must be a list"),
        ([{"choice": "1"}], "Each item"),
        ([VOTE | {"choice": "3"}], "Unknown choice"),
        ([VOTE, VOTE], "twice"),
        ([VOTE | {"votes": True}], "Not a number"),
        ([VOTE, {"choice": "2", "votes": 3}], "must come first"),
    ],
)
def test_votes_are_checked(votes, reason):
    assert reason in problem(votes, {"1", "2"})
    assert problem([VOTE], {"1"}) is None


@pytest.mark.django_db
def test_a_result_typed_by_hand_is_checked():
    load_elections()
    result = Result.objects.first()
    assert "Élection présidentielle de 2020 (1)" in str(result)
    result.full_clean(validate_constraints=False)
    result.votes = [{"choice": "yes", "votes": 1}]
    with pytest.raises(ValidationError, match="Unknown choice"):
        result.full_clean(validate_constraints=False)
    with pytest.raises(ValidationError, match="colour"):
        Affiliation(scheme="a", code="b", name="c", color="blue").full_clean()


@pytest.mark.django_db
def test_the_admin_shows_everything(admin_client):
    load_elections()
    for model in ("source", "affiliation", "election", "choice", "result"):
        assert admin_client.get(f"/admin/django_elections/{model}/").status_code == 200
    election = Election.objects.first()
    page = admin_client.get(f"/admin/django_elections/election/{election.pk}/change/")
    assert page.status_code == 200


@pytest.mark.django_db
def test_the_demo_runs_twice(capsys):
    call_command("demo")
    call_command("demo")
    assert Result.objects.count() == 5
