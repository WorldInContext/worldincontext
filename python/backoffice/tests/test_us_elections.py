import csv
import io
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest

from worldincontext.politics.elections.records import ElectionRecord
from worldincontext.providers import us_elections
from worldincontext.providers.us_elections import UsElectionsProvider, election_day

STATES = "1976-2024-president.csv"
COUNTIES = "countypres_2000-2024.csv"
BY_STATE = ["year", "state", "state_fips", "candidate", "party_detailed", "candidatevotes"]
BY_COUNTY = [
    "year", "state_po", "county_name", "county_fips", "candidate", "party",
    "candidatevotes", "mode",
]  # fmt: skip


def table(header, rows):
    text = io.StringIO()
    csv.writer(text).writerows([header, *rows])
    return text.getvalue()


ARIZONA, NEW_YORK = (2024, "ARIZONA", "4"), (2024, "NEW YORK", "36")
STATE_ROWS = [
    (*ARIZONA, "TRUMP, DONALD J.", "REPUBLICAN", "6000"),
    (*ARIZONA, "HARRIS, KAMALA D.", "DEMOCRAT", "4000"),
    (*NEW_YORK, "HARRIS, KAMALA D.", "DEMOCRAT", "5000"),
    # The same candidate on the list of another party.
    (*NEW_YORK, "HARRIS, KAMALA D.", "WORKING FAMILIES", "1000"),
    (*NEW_YORK, "TRUMP, DONALD J.", "REPUBLICAN", "3000"),
    (*NEW_YORK, "OLIVER, CHASE", "LIBERTARIAN", "100"),
    (*NEW_YORK, "", "LIBERTARIAN", "10"),
    (*NEW_YORK, "CHASE OLIVER", "", "5"),
    (*NEW_YORK, "BLANKENSHIP, DON", "CONSTITUTION", "3"),
    (*NEW_YORK, "SCATTERING", "", "2"),
    (*NEW_YORK, "UNDERVOTES", "", "70"),
    (*NEW_YORK, "VOID", "", "40"),
    (1988, "ARIZONA", "4", "BUSH, GEORGE H.W.", "REPUBLICAN", "700"),
]


def county(state, name, code, votes, mode="TOTAL"):
    people = {
        "R": ("DONALD J TRUMP", "REPUBLICAN"),
        "D": ("KAMALA D HARRIS", "DEMOCRAT"),
        "G": ("OTHER", "GREEN"),
        "O": ("OTHER", "OTHER"),
        "U": ("UNDERVOTES", ""),
    }
    return [(2024, state, name, code, *people[key], number, mode) for key, number in votes.items()]


COUNTY_ROWS = [
    *county("AZ", "APACHE", "4001", {"R": 10, "D": 20, "O": 3, "U": 5}),
    *county("AZ", "APACHE", "4001", {"R": 4, "D": 9}, mode="EARLY"),
    *county("AZ", "PIMA", "4019", {"R": 1, "D": 2}, mode="EARLY"),
    *county("AZ", "PIMA", "4019", {"R": 3, "D": "NA"}, mode="ELECTION DAY"),
    *county("MO", "JACKSON", "29095", {"R": 100, "D": 50}),
    *county("MO", "KANSAS CITY", "36000", {"R": 20, "D": 80}),
    *county("SD", "OGLALA LAKOTA", "46113", {"R": 1, "D": 9}),
    *county("AK", "DISTRICT 13", "2013", {"R": 1, "D": 9}),
    *county("RI", "FEDERAL PRECINCT", "NA", {"R": 1, "D": 9}),
    *county("VA", "BEDFORD", "51515", {"R": 0, "D": 0}),
]


@pytest.fixture
def records(tmp_path):
    path = tmp_path / "file"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(STATES, table(BY_STATE, STATE_ROWS))
        # A row that is there twice only counts once.
        archive.writestr(COUNTIES, table(BY_COUNTY, [*COUNTY_ROWS, COUNTY_ROWS[0]]))
    return list(UsElectionsProvider().read(path))


@pytest.fixture
def results(records):
    return {one.place: one for one in records if getattr(one, "election", "").endswith("2024")}


def test_the_candidates_are_named_once_and_the_smallest_are_together(records):
    old, new = [one for one in records if isinstance(one, ElectionRecord)]
    assert (old.held_on, new.held_on) == (date(1988, 11, 8), date(2024, 11, 5))
    assert {one.code: one.name for one in new.choices} == {
        "trump": "Donald Trump",
        "harris": "Kamala Harris",
        "oliver": "Chase Oliver",
        "others": "Autres candidats",
    }
    assert "comté" in new.note
    assert "comté" not in old.note
    assert old.choices[0].name == "George H. W. Bush"


def test_the_states_make_up_the_country_without_the_blank_ballots(results):
    assert results["36"].votes == {"harris": 6000, "trump": 3000, "oliver": 115, "others": 5}
    assert results["36"].expressed == 9120
    assert results["36"].voters is None
    assert results["USA"].votes == {"harris": 10000, "trump": 9000, "oliver": 115, "others": 5}
    assert results["USA"].expressed == 19120


def test_the_counties_have_one_result_whatever_the_way_of_voting(results):
    counties = {place: one.votes for place, one in results.items() if len(place) == 5}
    assert counties == {
        "04001": {"trump": 10, "harris": 20, "others": 3},
        "04019": {"trump": 4, "harris": 2},
        "29095": {"trump": 120, "harris": 130},  # With its part of Kansas City.
        "46102": {"trump": 1, "harris": 9},
    }
    assert results["29095"].label == "Jackson, MO"


def test_someone_new_is_named_as_in_the_file():
    assert us_elections._choice("NEWCOMER", 2028).name == "Newcomer"


@pytest.mark.parametrize(
    ("year", "day"), [(1976, 2), (1988, 8), (2000, 7), (2016, 8), (2020, 3), (2024, 5)]
)
def test_the_day_is_the_tuesday_after_the_first_monday(year, day):
    assert election_day(year) == date(year, 11, day)


def test_the_file_of_the_package_has_every_election(tmp_path):
    provider = UsElectionsProvider()
    path = tmp_path / "file"
    provider.fetch(SimpleNamespace(url=provider.dataset_url), path)
    records = list(provider.read(path))
    elections = [one for one in records if isinstance(one, ElectionRecord)]
    assert [one.held_on.year for one in elections] == list(range(1976, 2025, 4))
    # Each candidate has a party: a new one must be added to the provider.
    assert all(choice.affiliation for one in elections for choice in one.choices)
    [country] = [
        one for one in records
        if getattr(one, "election", "") == "us-presidential-2024" and one.place == "USA"
    ]  # fmt: skip
    assert country.votes["trump"] == 77302580
    counties = [one for one in records if len(one.place) == 5]
    assert len(counties) > 7 * 3000
