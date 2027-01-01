"""The laureates, from a small answer of the Nobel Foundation."""

from datetime import date

import pytest
from django.core.management import call_command
from django_biographies.models import Person, Step
from django_data_bridge.models import Issue
from django_data_coverage.models import SourceRule

from worldincontext.providers.nobel import NobelProvider


def _place(name, item, latitude="52.25", longitude="21.0"):
    return {
        "city": {"en": name},
        "cityNow": {
            "en": name,
            "sameAs": [f"https://www.wikidata.org/wiki/{item}"],
            "latitude": latitude,
            "longitude": longitude,
        },
    }


def _page(url):
    return [{"rel": "external", "href": url}]


def _prize(category, year, awarded, **more):
    return {
        "awardYear": year,
        "category": {"en": category},
        "dateAwarded": awarded,
        "prizeStatus": "received",
        "motivation": {"en": '"for their work"'},
        "links": _page(f"https://www.nobelprize.org/{category}/{year}"),
        **more,
    }


SORBONNE = {"name": {"en": "Sorbonne University"}, **_place("Paris", "Q90", "48.85", "2.35")}
LAUREATES = [
    {
        "id": "6",
        "knownName": {"en": "Marie Curie"},
        "wikidata": {"id": "Q7186"},
        "birth": {"date": "1867-11-07", "place": _place("Warsaw", "Q270")},
        "death": {"date": "1934-07-04", "place": {"city": {"en": "Sallanches"}}},
        "links": _page("https://www.nobelprize.org/laureate/6"),
        "nobelPrizes": [
            _prize("Physics", "1903", "1904-11-10"),
            _prize("Chemistry", "1911", "1911-11-07", affiliations=[SORBONNE]),
        ],
    },
    {
        "id": "637",
        "knownName": {"en": "Jean-Paul Sartre"},
        "wikidata": {"id": "Q9364"},
        # Only the year: it must not hide a source that knows the day.
        "birth": {"date": "1905-00-00", "place": _place("Paris", "Q90")},
        "links": _page("https://www.nobelprize.org/laureate/637"),
        "nobelPrizes": [_prize("Literature", "1964", "1964-10-22", prizeStatus="declined")],
    },
    {
        "id": "0",
        "knownName": {"en": "Someone"},
        "birth": {"date": "1950-01-01"},
        "links": [],
        "nobelPrizes": [_prize("Peace", "2000", "2000-10-10")],
    },
    {"id": "482", "orgName": {"en": "Red Cross"}},
]


@pytest.fixture
def loaded(db, monkeypatch):
    # By pages, until the announced number.
    monkeypatch.setattr(
        NobelProvider,
        "_page",
        lambda self, session, offset: {
            "meta": {"count": len(LAUREATES)},
            "laureates": LAUREATES[offset : offset + 3],
        },
    )
    labels = {"Q7186": "Marie Curie", "Q270": "Varsovie", "Q90": "Paris"}
    monkeypatch.setattr(
        NobelProvider,
        "_labels",
        lambda self, session, items: {item: labels[item] for item in items if item in labels},
    )
    call_command("run_pipeline", "nobel-laureates")


def test_the_prizes_say_when_why_and_where(loaded):
    steps = Step.objects.filter(person="Q7186")
    assert set(steps.values_list("kind", "title", "location")) == {
        ("birth", "", "Varsovie"),
        ("death", "", "Sallanches"),
        ("award", "Prix Nobel de physique", ""),
        ("award", "Prix Nobel de chimie", ""),
        ("work", "Sorbonne University", "Paris"),
    }
    physics = steps.get(title="Prix Nobel de physique")
    assert physics.valid_from_earliest == date(1904, 11, 10)
    assert physics.detail == "Prix de l’année 1903. Motif, en anglais : for their work"


def test_a_laureate_who_said_no_is_told(loaded):
    sartre = Step.objects.get(person="Q9364")
    assert sartre.kind == "award"
    assert sartre.detail.startswith("Prix refusé. ")


def test_organizations_are_left_out_and_unlinked_people_are_reported(loaded):
    assert set(Person.objects.values_list("code", flat=True)) == {"Q7186", "Q9364"}
    assert any("not linked to Wikidata" in issue.reason for issue in Issue.objects.all())


def test_it_is_right_about_the_prizes_but_not_about_the_names(loaded):
    rules = SourceRule.objects.filter(dataset__code="nobel-laureates")
    assert dict(rules.values_list("subject_kind", "position")) == {"person": 1, "step": 0}
    assert set(rules.values_list("authority", flat=True)) == {"international"}
